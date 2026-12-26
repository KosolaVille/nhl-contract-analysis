"""Beat the model (Ville 2026-12-26): five real contracts a day, the same for everyone. Pure
functions; the /quiz route feeds them."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from hashlib import sha256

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


def pick(contract_ids: Sequence[int], number: int) -> list[int]:
    """Day `number` (from 0): every deal comes up once before any comes back, in an order
    that looks random. A leftover too small for a day is skipped until the next round."""
    days = len(contract_ids) // DEALS
    if not days or number < 0:
        return []
    lap, at = divmod(number, days)
    order = sorted(contract_ids, key=lambda c: sha256(f"{lap}:{c}".encode()).digest())
    return order[at * DEALS : (at + 1) * DEALS]
