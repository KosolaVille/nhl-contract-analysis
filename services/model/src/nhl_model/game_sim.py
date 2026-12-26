"""Plays a game out in half-minute steps and reads every bet from the same result. Pure.

A team's scoring rate depends on the lead and the time: a team behind presses, and near the
end it pulls the goalie, which brings goals at both ends. `Tempo` holds those factors, counted
from past goals. From the chance to win and the mean number of goals, `solve` finds the two
teams' strengths that give exactly those, so nothing here can disagree with the forecast on
the site. The same works from a bookmaker's winner and total odds: what the game would then
be worth in the other markets.

Nothing is drawn at random: the chance of every score is carried from step to step.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import log

import numpy as np

BOUNDS = (0, 1200, 2400, 3000, 3300, 3480, 3540, 3600)  # seconds; the factors change here
MAX_LEAD = 4  # a bigger lead counts as this
STEP = 30
GOALS = 13  # a team's goals in regulation: 0..12
TOTAL_FEATURES = ("league", "xg", "goals")

_I, _J = np.meshgrid(np.arange(GOALS), np.arange(GOALS), indexing="ij")
_LEAD = np.clip(_I - _J, -MAX_LEAD, MAX_LEAD) + MAX_LEAD


@dataclass(frozen=True)
class Tempo:
    factor: np.ndarray  # [own lead + MAX_LEAD, time band]; 1 = the average rate
    overtime: tuple[float, float]  # log-odds of the home team: intercept, slope on log(home/away)


@dataclass(frozen=True)
class Played:
    """The chances of one game's scores."""

    regulation: np.ndarray  # [home goals, away goals] after 60 minutes
    first: np.ndarray  # the same after the first period
    home_overtime: float  # chance that the home team wins once level

    @property
    def level(self) -> float:
        return float(np.trace(self.regulation))

    @property
    def home_win(self) -> float:
        return self.margin(1) - self.level * (1.0 - self.home_overtime)

    @property
    def goals(self) -> float:
        """The mean, the deciding goal of overtime or the shootout included."""
        return float((self.regulation * (_I + _J)).sum()) + self.level

    def margin(self, by: int) -> float:
        """Chance that the home team wins by at least `by`; `by` = 1 counts a level game too."""
        d = _I - _J
        return float(self.regulation[(d >= by) | ((by == 1) & (d == 0))].sum())

    def away_margin(self, by: int) -> float:
        """By two or more only: no overtime can bring that."""
        if by < 2:
            raise ValueError("away_margin is for two goals or more")
        return float(self.regulation[by <= _J - _I].sum())

    def over(self, line: float) -> tuple[float, float]:
        """Total goals: (chance of over if the bet stands, chance of exactly the line)."""
        t = _I + _J + (_I == _J)
        push = float(self.regulation[t == line].sum())
        return float(self.regulation[t > line].sum()) / (1.0 - push), push

    def team_over(self, line: float) -> tuple[float, float]:
        """Goals of the home and of the away team in regulation."""
        return float(self.regulation[line < _I].sum()), float(self.regulation[line < _J].sum())

    def first_period_over(self, line: float) -> float:
        return float(self.first[line < _I + _J].sum())


def _play(home: np.ndarray, away: np.ndarray, tempo: Tempo) -> tuple[np.ndarray, np.ndarray]:
    """[game, home goals, away goals] after 60 and 20 minutes. Rates are goals per 60 minutes."""
    p = np.zeros((len(home), GOALS, GOALS))
    p[:, 0, 0] = 1.0
    share = STEP / 3600
    rates = {}
    first = p
    for t in range(0, 3600, STEP):
        band = int(np.searchsorted(BOUNDS, t, side="right")) - 1
        if band not in rates:
            f = tempo.factor[:, band]
            rates[band] = (
                home[:, None, None] * f[_LEAD] * share,
                away[:, None, None] * f[2 * MAX_LEAD - _LEAD] * share,
            )
        up, down = p * rates[band][0], p * rates[band][1]
        p = p - up - down
        p[:, 1:] += up[:, :-1]
        p[:, :, 1:] += down[:, :, :-1]
        p[:, -1] += up[:, -1]  # the last row keeps what would go past it
        p[:, :, -1] += down[:, :, -1]
        if t + STEP == BOUNDS[1]:
            first = p
    return p, first


def play(home: np.ndarray, away: np.ndarray, tempo: Tempo) -> list[Played]:
    reg, first = _play(home, away, tempo)
    a, b = tempo.overtime
    ot = 1.0 / (1.0 + np.exp(-(a + b * np.log(home / away))))
    return [Played(r, f, float(o)) for r, f, o in zip(reg, first, ot, strict=True)]


def _summary(x: np.ndarray, tempo: Tempo) -> np.ndarray:
    """[game, (log-odds of a home win, log mean goals)] for log rates [game, (home, away)]."""
    reg, _ = _play(np.exp(x[:, 0]), np.exp(x[:, 1]), tempo)
    a, b = tempo.overtime
    ot = 1.0 / (1.0 + np.exp(-(a + b * (x[:, 0] - x[:, 1]))))
    level = (reg * (_I == _J)).sum(axis=(1, 2))
    win = (reg * (_I > _J)).sum(axis=(1, 2)) + level * ot
    goals = (reg * (_I + _J)).sum(axis=(1, 2)) + level
    return np.column_stack([np.log(win / (1.0 - win)), np.log(goals)])


def solve(home_win: np.ndarray, goals: np.ndarray, tempo: Tempo) -> tuple[np.ndarray, np.ndarray]:
    """The two teams' scoring rates that give these chances to win and mean goals."""
    want = np.column_stack([np.log(home_win / (1.0 - home_win)), np.log(goals)])
    edge = want[:, 0] * 0.25
    x = np.column_stack([want[:, 1] - log(2.1) + edge, want[:, 1] - log(2.1) - edge])
    for _ in range(12):
        off = _summary(x, tempo) - want
        if np.abs(off).max() < 1e-7:
            break
        jac = np.empty((len(x), 2, 2))
        for k in range(2):
            moved = x.copy()
            moved[:, k] += 1e-4
            jac[:, :, k] = (_summary(moved, tempo) - want - off) / 1e-4
        x = x - np.linalg.solve(jac, off[:, :, None])[:, :, 0]
    return np.exp(x[:, 0]), np.exp(x[:, 1])


# ------------------------------------------------------------------------ fit
def count_tempo(games: list[list[tuple[int, bool]]], prior: float = 30.0) -> np.ndarray:
    """The factors from each game's regulation goals: (second, by the home team), in order.
    Both teams are pooled, each seen from its own side."""
    n = len(BOUNDS) - 1
    seconds, scored = np.zeros((2 * MAX_LEAD + 1, n)), np.zeros((2 * MAX_LEAD + 1, n))
    low, high = np.array(BOUNDS[:-1]), np.array(BOUNDS[1:])

    def row(lead: int) -> int:
        return max(-MAX_LEAD, min(MAX_LEAD, lead)) + MAX_LEAD

    for goals in games:
        lead, since = 0, 0
        for sec, home in goals:
            on = np.maximum(np.minimum(high, sec) - np.maximum(low, since), 0)
            seconds[row(lead)] += on
            seconds[row(-lead)] += on
            band = max(int(np.searchsorted(BOUNDS, sec, side="left")) - 1, 0)
            scored[row(lead if home else -lead), band] += 1
            lead += 1 if home else -1
            since = sec
        on = np.maximum(high - np.maximum(low, since), 0)
        seconds[row(lead)] += on
        seconds[row(-lead)] += on
    rate = scored.sum() / seconds.sum()
    return (scored + prior) / (seconds * rate + prior)
