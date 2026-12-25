"""Chances for the paper bets: total goals and the puck line. Pure functions.

No real bets are placed (Ville 2026-12-26); docs/paper-bets.md has the rules and the tests.

- winner: the game model's chance, overtime and shootout included, as bookmakers settle it.
- total: goals of both teams, the shootout winner's extra goal included. The mean comes from
  the league's scoring and both teams' form; the shape is Poisson times a fitted factor per
  number of goals, because a hockey game cannot end level.
- puck line: a win by two or more, from the game model's log-odds. A fit on all of the game
  model's inputs was no better.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from math import exp, log
from statistics import median

import numpy as np
from scipy.stats import poisson

from nhl_model.game_model import State

TOTAL_FEATURES = ("league", "xg", "goals")
MAX_GOALS = 20
RIDGE = 50.0
MIN_EDGE = 0.03  # expected return a bet needs, at the middle price
MIN_BOOKS = 3
# A book's two prices together: outside this it is an error or not a two-way bet.
BOOK_SUM = (1.0, 1.15)


def total_features(state: State, home: str, away: str) -> dict[str, float]:
    h, a = state.team(home), state.team(away)
    both = {m: h.off[m] + h.dfn[m] + a.off[m] + a.dfn[m] for m in ("xg", "goals")}
    return {"league": state.mean["goals"], **both}


@dataclass(frozen=True)
class BetModel:
    intercept: float
    coef: dict[str, float]
    shape: tuple[float, ...]  # factor on the Poisson chance of 0, 1, ... goals
    home_by_two: tuple[float, float]  # intercept and slope on the home team's log-odds
    away_by_two: tuple[float, float]  # the same on the away team's
    games: int

    def mean_goals(self, x: Mapping[str, float]) -> float:
        return exp(self.intercept + sum(c * x[k] for k, c in self.coef.items()))

    def goals(self, mean: float) -> np.ndarray:
        p = poisson.pmf(np.arange(MAX_GOALS + 1), mean) * np.array(self.shape)
        return p / p.sum()

    def total(self, mean: float, line: float) -> tuple[float, float]:
        """(chance of over if the bet stands, chance of exactly the line)."""
        p = self.goals(mean)
        k = np.arange(MAX_GOALS + 1)
        push = float(p[k == line].sum())
        return float(p[k > line].sum()) / (1.0 - push), push

    def puck_line(self, home_win: float, point: float) -> float:
        """Chance that the home team covers -1.5 or +1.5."""
        z = log(home_win / (1.0 - home_win))
        if point == -1.5:
            return _logistic(self.home_by_two, z)
        if point == 1.5:
            return 1.0 - _logistic(self.away_by_two, -z)
        raise ValueError(f"puck line {point}")

    def other_line(self, kind: str, point: float, p: float, wanted: float) -> float:
        """What a market's chance at one line means at another line."""

        def chance(strength: float, line: float) -> float:
            if kind == "total":
                return self.total(exp(strength), line)[0]
            return self.puck_line(1.0 / (1.0 + exp(-strength)), line)

        low, high = (log(2.0), log(15.0)) if kind == "total" else (-4.0, 4.0)
        for _ in range(40):
            mid = (low + high) / 2
            low, high = (mid, high) if chance(mid, point) < p else (low, mid)
        return chance(low, wanted)

    def dumps(self) -> str:
        return json.dumps(
            {
                "intercept": round(self.intercept, 5),
                "coef": {k: round(v, 5) for k, v in self.coef.items()},
                "shape": [round(v, 4) for v in self.shape],
                "home_by_two": [round(v, 5) for v in self.home_by_two],
                "away_by_two": [round(v, 5) for v in self.away_by_two],
                "games": self.games,
            },
            indent=1,
        )

    @classmethod
    def loads(cls, text: str) -> BetModel:
        d = json.loads(text)
        return cls(d["intercept"], d["coef"], tuple(d["shape"]), tuple(d["home_by_two"]),
                   tuple(d["away_by_two"]), d["games"])  # fmt: skip


def _logistic(line: tuple[float, float], z: float) -> float:
    return 1.0 / (1.0 + exp(-(line[0] + line[1] * z)))


# ------------------------------------------------------------------------ fit
def _shape(mean: np.ndarray, goals: np.ndarray) -> np.ndarray:
    """Factors that make the average forecast match how often each number of goals came."""
    k = np.arange(MAX_GOALS + 1)
    base = poisson.pmf(k[None], mean[:, None])
    seen = np.bincount(np.minimum(goals, MAX_GOALS), minlength=MAX_GOALS + 1) + 0.5
    r = np.ones(MAX_GOALS + 1)
    for _ in range(50):
        p = base * r
        p /= p.sum(axis=1, keepdims=True)
        r *= seen / (p.sum(axis=0) + 0.5)
        r /= r[6]
    return r


def _line(z: np.ndarray, y: np.ndarray) -> tuple[float, float]:
    """Logistic regression on one input."""
    X = np.column_stack([np.ones(len(z)), z])
    b = np.zeros(2)
    for _ in range(50):
        p = 1.0 / (1.0 + np.exp(-X @ b))
        step = np.linalg.solve((X * (p * (1 - p))[:, None]).T @ X, X.T @ (y - p))
        b += step
        if np.abs(step).max() < 1e-9:
            break
    return float(b[0]), float(b[1])


def fit(
    rows: Sequence[Mapping[str, float]], home_logit: Sequence[float],
    score: Sequence[tuple[int, int]], puck_line: bool = True,
) -> BetModel:  # fmt: skip
    """`score`: goals of home and away, final result."""
    home, away = np.array(score).T
    goals = home + away
    X = np.array([[r[k] for k in TOTAL_FEATURES] for r in rows], dtype=float)
    mean, sd = X.mean(axis=0), X.std(axis=0)
    sd[sd == 0] = 1.0
    Z = np.column_stack([np.ones(len(X)), (X - mean) / sd])
    pen = np.full(Z.shape[1], RIDGE)
    pen[0] = 0.0
    b = np.zeros(Z.shape[1])
    b[0] = log(goals.mean())
    for _ in range(50):  # ridge Poisson regression
        mu = np.exp(Z @ b)
        step = np.linalg.solve((Z * mu[:, None]).T @ Z + np.diag(pen), Z.T @ (goals - mu) - pen * b)
        b += step
        if np.abs(step).max() < 1e-9:
            break
    coef = b[1:] / sd
    z = np.asarray(home_logit, dtype=float)
    return BetModel(
        float(b[0] - coef @ mean),
        {k: float(c) for k, c in zip(TOTAL_FEATURES, coef, strict=True)},
        tuple(float(v) for v in _shape(np.exp(Z @ b), goals)),
        _line(z, (home - away >= 2).astype(float)) if puck_line else (0.0, 0.0),
        _line(-z, (away - home >= 2).astype(float)) if puck_line else (0.0, 0.0),
        len(goals),
    )


# ---------------------------------------------------------------- the market
@dataclass(frozen=True)
class Quote:
    book: str
    point: float
    price_a: float  # decimal; home or over
    price_b: float


@dataclass(frozen=True)
class Market:
    point: float
    books: int
    p: float  # the market's chance of a: margin removed book by book, then the middle one
    price_a: float  # the middle price
    price_b: float
    best_a: float
    best_b: float


def _fair(q: Quote) -> float:
    return q.price_b / (q.price_a + q.price_b)


def _usable(q: Quote) -> bool:
    return BOOK_SUM[0] <= 1 / q.price_a + 1 / q.price_b <= BOOK_SUM[1]


def market(quotes: Iterable[Quote], point: float | None = None) -> Market | None:
    """The line most books offer (on a tie the most even one), or the given line."""
    by: dict[float, list[Quote]] = defaultdict(list)
    for q in quotes:
        if _usable(q) and (point is None or q.point == point):
            by[q.point].append(q)
    if not by:
        return None
    line, qs = min(
        by.items(), key=lambda x: (-len(x[1]), abs(median(map(_fair, x[1])) - 0.5), x[0])
    )
    if len(qs) < MIN_BOOKS:
        return None
    a, b = [q.price_a for q in qs], [q.price_b for q in qs]
    return Market(line, len(qs), median(map(_fair, qs)), median(a), median(b), max(a), max(b))


def expected_return(p: float, push: float, price: float) -> float:
    """Of one unit; `p` is the chance to win when the bet is not returned."""
    return (1.0 - push) * (p * price - 1.0)


def choose(p: float, push: float, m: Market) -> tuple[str | None, float]:
    """The side to bet, or None, and the expected return of the better side."""
    ea = expected_return(p, push, m.price_a)
    eb = expected_return(1.0 - p, push, m.price_b)
    side, edge = ("a", ea) if ea >= eb else ("b", eb)
    return (side if edge >= MIN_EDGE else None), edge


def outcome(kind: str, point: float, home: int, away: int) -> str:
    """Final score, overtime and shootout included."""
    x = {"winner": home - away, "puck_line": home - away + point, "total": home + away - point}
    return "a" if x[kind] > 0 else "b" if x[kind] < 0 else "push"


def profit(bet: str, result: str, price: float) -> float:
    if result in ("push", "void"):
        return 0.0
    return price - 1.0 if bet == result else -1.0
