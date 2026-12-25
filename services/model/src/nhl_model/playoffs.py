"""Chance to make the playoffs: the rest of the season played many times. Pure functions.

The game model's log-odds are additive, so every team has one number, its strength: form,
lineup and goalie. Of a coming game, log-odds of a home win = home ice + rest + strength of the
home team - strength of the away team. Each run draws how far every team really is from its
estimate (the same for all its games in that run) and then a result for every game left.

The browser repeats the same steps for a trade (services/frontend/src/playoffOdds.ts).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np

from nhl_model.game_model import Fit, PlayedGame, State

NO_GOALIE_RATE = -0.03  # a call-up when a team has no goalie left; a judgment, below average


@dataclass(frozen=True)
class Record:
    points: int = 0
    reg_wins: int = 0  # the first tie-breaker
    row: int = 0  # regulation and overtime wins, the second


@dataclass(frozen=True)
class Fixture:
    home: str
    away: str
    edge: float  # home ice and rest, log-odds


@dataclass(frozen=True)
class Chances:
    """How a game ends, given the home team's chance to win it."""

    past_regulation: float
    overtime_slope: float  # of the edge over even, how much is left past regulation
    shootout: float  # share of the games past regulation

    def bounds(self, p: np.ndarray) -> list[np.ndarray]:
        """Cumulative: home in regulation, overtime, shootout; away in shootout, overtime."""
        ot = self.past_regulation
        home_ot = ot * (0.5 + self.overtime_slope * (p - 0.5))
        away_ot = ot - home_ot
        reg = np.clip(p - home_ot, 0.0, 1.0 - ot)
        so = self.shootout
        return [
            reg,
            reg + home_ot * (1 - so),
            reg + home_ot,
            reg + home_ot + away_ot * so,
            reg + ot,
        ]


def form(state: State, fit: Fit, team: str) -> float:
    """The part of a team's strength that comes from its games, not from who plays."""
    t, c = state.team(team), fit.coef
    return (
        c["xg"] * (t.off["xg"] - t.dfn["xg"])
        + c["goals"] * (t.off["goals"] - t.dfn["goals"])
        + c["win_pct"] * (t.points + 10) / (t.games + 20)
    )


def goalie_rate(rates: Mapping[int, float], starts: Mapping[int, int]) -> float:
    """A team's goaltending in the games left: its two goalies with the most of the last ten
    starts share them the same way. The simulator's goalieShares does the same."""
    two = sorted(rates, key=lambda g: (-starts.get(g, 0), -rates[g]))[:2]
    if not two:
        return NO_GOALIE_RATE
    n = sum(starts.get(g, 0) for g in two)
    return sum(rates[g] * (starts.get(g, 0) / n if n else 1 / len(two)) for g in two)


def record_after(records: dict[str, Record], g: PlayedGame) -> None:
    """Adds a finished game to the table."""
    home = g.home.goals > g.away.goals
    for side, won in ((g.home, home), (g.away, not home)):
        r = records.get(side.team, Record())
        records[side.team] = Record(
            r.points + (2 if won else int(g.past_regulation)),
            r.reg_wins + (won and not g.past_regulation),
            r.row + (won and not g.shootout),
        )


def simulate(
    records: Mapping[str, Record], fixtures: Sequence[Fixture], strength: Mapping[str, float],
    sd: float, chances: Chances, runs: int, seed: int = 1,
) -> tuple[list[str], np.ndarray, np.ndarray]:  # fmt: skip
    """(teams, points, rank key), the arrays runs x teams. The key orders teams by points,
    regulation wins, regulation and overtime wins, then at random."""
    teams = sorted(records)
    at = {t: i for i, t in enumerate(teams)}
    rng = np.random.default_rng(seed)
    s = np.array([strength[t] for t in teams]) + sd * rng.standard_normal((runs, len(teams)))
    table = {
        k: np.tile(np.array([getattr(records[t], k) for t in teams], dtype=float), (runs, 1))
        for k in ("points", "reg_wins", "row")
    }
    for f in fixtures:
        h, a = at[f.home], at[f.away]
        b = chances.bounds(1.0 / (1.0 + np.exp(-(f.edge + s[:, h] - s[:, a]))))
        u = rng.random(runs)
        home = u < b[2]
        past = (u >= b[0]) & (u < b[4])
        shootout = (u >= b[1]) & (u < b[3])
        table["points"][:, h] += np.where(home, 2, past)
        table["points"][:, a] += np.where(home, past, 2)
        table["reg_wins"][:, h] += home & ~past
        table["reg_wins"][:, a] += ~home & ~past
        table["row"][:, h] += home & ~shootout
        table["row"][:, a] += ~home & ~shootout
    key = table["points"] * 1e4 + table["reg_wins"] * 1e2 + table["row"]
    return teams, table["points"], key + rng.random(key.shape)


def qualified(
    teams: Sequence[str], key: np.ndarray, groups: Mapping[str, tuple[str, str]]
) -> np.ndarray:
    """Runs x teams: in the playoffs. The top three of each division and the two best of the
    rest in each conference. `groups`: team -> (conference, division)."""
    made = np.zeros(key.shape, dtype=bool)
    rows = np.arange(len(key))[:, None]
    for conference in sorted({groups[t][0] for t in teams}):
        inside = np.array([groups[t][0] == conference for t in teams])
        for division in sorted({groups[t][1] for t in teams if groups[t][0] == conference}):
            cols = np.array([i for i, t in enumerate(teams) if groups[t][1] == division])
            top = np.argsort(-key[:, cols], axis=1)[:, :3]
            made[rows, cols[top]] = True
        rest = np.where(inside & ~made, key, -np.inf)
        made[rows, np.argsort(-rest, axis=1)[:, :2]] = True
    return made
