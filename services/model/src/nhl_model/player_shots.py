"""How many shots on goal a skater gets in his next game. Pure functions.

A log-linear Poisson mean from his recent games (half-lives of 5, 20 and 80 games: shots on
goal, shot attempts and ice time a game), home ice and the shots the opponent allows. The
spread around the mean is a negative binomial. Read before `update`, so a forecast never sees
its own game. The ice time is always the usual one, never that of the game to forecast.

Tried on 2021-22..2026-27 and left out because they did not help: position, back-to-backs,
power-play share, shot quality, the team's own shots, the chance to win, the score of the
game (a player shoots about as much in wins as in losses) and gradient boosting.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from math import log

import numpy as np
from scipy.stats import nbinom

from nhl_model.loglinear import LogLinear

HALF_LIVES = (5, 20, 80)
FADE = 0.5 ** (1.0 / np.array(HALF_LIVES, dtype=float))
FEATURES = (
    *(f"{k}{h}" for h in HALF_LIVES for k in ("shots", "attempts", "minutes")),
    "games", "home", "opponent",
)  # fmt: skip
MIN_GAMES = 5.0  # fewer (faded) games: no forecast
PRIOR_MINUTES = 30.0
SPREAD = 20.0  # negative binomial size
TEAM_STEP = 0.06
TEAM_CARRY = 0.6  # over the summer


@dataclass(frozen=True)
class Night:
    """One skater's game: minutes, shots on goal, shot attempts that were not blocked."""

    minutes: float
    shots: int
    attempts: int


@dataclass
class ShotState:
    season_id: int | None = None
    league: float = 30.0  # shots on goal a team gets in a game
    allowed: dict[str, float] = field(default_factory=dict)
    # player -> [minutes, shots, attempts, games] x half-lives, faded sums
    players: dict[int, np.ndarray] = field(default_factory=dict)

    def start_season(self, season_id: int) -> None:
        if season_id != self.season_id:
            self.season_id = season_id
            for t, v in self.allowed.items():
                self.allowed[t] = self.league + TEAM_CARRY * (v - self.league)

    def features(self, player: int, home: bool, opponent: str) -> list[float] | None:
        """In the order of FEATURES; None for a player seen too little."""
        s = self.players.get(player)
        if s is None or s[3, -1] < MIN_GAMES:
            return None
        out = []
        for minutes, shots, attempts, games in s.T.tolist():
            each = minutes / games
            per = each / (minutes + PRIOR_MINUTES)
            out += [log(shots * per + 0.3), log(attempts * per + 0.5), log(each + 1.0)]
        against = log(self.allowed.get(opponent, self.league))
        return [*out, log(s[3, -1] + 1.0), float(home), against]

    def update(self, team: str, opponent: str, skaters: Mapping[int, Night], shots: int) -> None:
        """One team's side of a finished game; `shots` is the whole team's."""
        old = self.allowed.get(opponent, self.league)
        self.allowed[opponent] = old + TEAM_STEP * (shots - old)
        self.league += 0.002 * (shots - self.league)
        for p, n in skaters.items():
            seen = np.array([n.minutes, n.shots, n.attempts, 1.0])[:, None]
            self.players[p] = self.players.get(p, 0.0) * FADE + seen

    def dump(self, keep: Iterable[int]) -> dict:
        on = set(keep)
        return {
            "season_id": self.season_id,
            "league": round(self.league, 3),
            "allowed": {t: round(v, 3) for t, v in sorted(self.allowed.items())},
            "players": {
                str(p): [round(v, 2) for v in s.ravel().tolist()]
                for p, s in sorted(self.players.items())
                if p in on
            },
        }

    @classmethod
    def load(cls, d: dict) -> ShotState:
        return cls(
            d["season_id"],
            d["league"],
            dict(d["allowed"]),
            {int(p): np.array(v).reshape(4, len(HALF_LIVES)) for p, v in d["players"].items()},
        )


def expected(model: LogLinear, x: list[float]) -> float:
    return model.mean(dict(zip(FEATURES, x, strict=True)))


def over(mean: float | np.ndarray, line: float) -> np.ndarray:
    """Chance of more shots than a half line such as 2.5."""
    if line % 1 != 0.5:
        raise ValueError(f"not a half line: {line}")
    return nbinom.sf(int(line), SPREAD, SPREAD / (SPREAD + mean))
