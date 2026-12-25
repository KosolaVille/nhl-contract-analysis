"""Reported contract talks (Ville, 2026-12-25): a star with leverage does not sign below an
offer he has already turned down.

Signed deals cannot say that about one player, but the press sometimes does. The likely price
is a guess with a known spread; a refused offer cuts off everything below it, and the player's
own ask (or the most a contract may pay) everything above. What is left is the new guess, by
the same rule for everyone in reported_talks.json.

Never used to test or fit the model: walk_forward knows nothing of these.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from math import exp, log
from pathlib import Path
from statistics import NormalDist

TALKS_FILE = Path(__file__).with_name("reported_talks.json")
# Standard deviation of log(signed / predicted at the signed length) in the walk-forward test,
# deals above 8% of the cap (60 deals since July 2024: 0.195).
SPREAD = 0.2
_N = NormalDist()


@dataclass(frozen=True)
class Talks:
    refused: float  # dollars a season he has turned down
    asked: float | None  # dollars a season his side wants
    years: int | None  # a length both sides have named
    as_of: date
    sources: list[dict[str, str]]  # publisher, url


@dataclass(frozen=True)
class Range:
    mean: float
    low: float  # half of the outcomes are between low and high
    high: float


def load_talks(season_id: int, path: Path = TALKS_FILE) -> dict[int, Talks]:
    """player_id -> talks about a deal that starts in season_id."""
    return {
        t["player_id"]: Talks(
            refused=float(t["refused"]),
            asked=float(t["asked"]) if t["asked"] else None,
            years=t["years"],
            as_of=date.fromisoformat(t["as_of"]),
            sources=t["sources"],
        )
        for t in json.loads(path.read_text(encoding="utf-8"))["talks"]
        if t["season_id"] == season_id
    }


def within(guess: float, talks: Talks, ceiling: float) -> Range:
    """The model's guess (the mean of a lognormal) given that he signs above what he refused
    and at most for what he asked or the ceiling. All in dollars."""
    top = min(talks.asked or ceiling, ceiling)
    if talks.refused >= top:  # refused the most he can get, or more than he asks: no room
        return Range(top, top, top)
    mu = log(guess) - SPREAD**2 / 2
    a, b = _N.cdf((log(talks.refused) - mu) / SPREAD), _N.cdf((log(top) - mu) / SPREAD)
    if b - a < 1e-6:  # the guess is nowhere near: the end closest to it
        end = talks.refused if guess < talks.refused else top
        return Range(end, end, end)

    def at(q: float) -> float:
        return exp(mu + SPREAD * _N.inv_cdf(a + q * (b - a)))

    steps = 200
    mean = sum(at((k + 0.5) / steps) for k in range(steps)) / steps
    return Range(mean, at(0.25), at(0.75))
