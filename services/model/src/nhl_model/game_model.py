"""Win probability of a game from the players in the lineup (Ville 2026-12-25). Pure functions.

The chance that the home team wins (overtime and shootout included) is a logistic function of
a few numbers known before the game, all home minus away:

- xg, goals: the team's 5v5 expected goals (score adjusted) and goals per game, for and
  against, adjusted for the opponents met. Updated after every game.
- win_pct: results so far this season, pulled toward one half; a game that went past
  regulation counts as a tie.
- lineup: goals above replacement (GAR) per game of the 18 skaters who play. Each skater has
  his GAR per hour from the three seasons before (as the contract values do, never the season
  at hand) times the ice time he usually gets, scaled so a team's ice time is always the same.
- lineup_change: the same, against the team's own recent average. The team numbers above
  already hold the usual lineup; this is what tonight's absences change.
- goalie: goals saved above expected per expected goal, older games fading, strongly shrunk.
- b2b_home, b2b_away: played the day before.

`State` holds what the season so far says; `State.update` adds one finished game. Features
must be read before the update, so a forecast never sees its own game.

What was tried on 2018-19..2025-26 and left out because it did not help: travel, shift
workloads, special-teams and style matchups, stars against depth, line continuity.
"""

from __future__ import annotations

import json
from collections import Counter, deque
from collections.abc import Callable, Container, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from math import exp, log

import numpy as np

FEATURES = (
    "xg", "goals", "win_pct", "lineup", "lineup_change", "goalie", "b2b_home", "b2b_away",
)  # fmt: skip
TEAM_SECONDS = 18_000.0  # five skaters for sixty minutes
DEFAULT_TOI = 660.0  # a skater we have not seen: a fourth-line night
GAR_K_SEC = 40_000.0  # ice time worth of prior toward replacement level
SEASON_WEIGHTS = (1.0, 0.6, 0.35)
RATING = {"xg": (0.02, 1.0), "goals": (0.01, 0.4)}  # (step, carried over the summer)
GOALIE_HALF_LIFE_DAYS = 365.0
GOALIE_K = 120.0  # expected goals worth of prior
TOI_STEP = 0.15
BASE_STEP = 0.05
RIDGE = 50.0  # on standardized coefficients


@dataclass(frozen=True)
class Side:
    team: str
    goals: int  # final score
    xg: float | None  # 5v5, score adjusted
    shot_goals: float | None  # goals on a goalie
    xg_all: float | None  # every situation, empty net left out: what the other goalie faced
    skaters: Mapping[int, float]  # player -> seconds played
    goalies: Mapping[int, float]
    starter: int | None


@dataclass(frozen=True)
class PlayedGame:
    game_id: int
    season_id: int
    day: date
    home: Side
    away: Side
    past_regulation: bool
    shootout: bool = False


def seasons_before(season_id: int) -> list[int]:
    y = season_id // 10_000
    return [(y - lag) * 10_000 + y - lag + 1 for lag in (1, 2, 3)]


def player_quality(
    gar: Mapping[int, Mapping[int, tuple[float, float]]], season_id: int
) -> dict[int, float]:
    """GAR per hour before the season: {season: {player: (gar, toi_sec)}}. Shrunk to 0."""
    num: Counter[int] = Counter()
    den: Counter[int] = Counter()
    for w, s in zip(SEASON_WEIGHTS, seasons_before(season_id), strict=True):
        for pid, (g, toi) in gar.get(s, {}).items():
            num[pid] += w * g * 3600.0
            den[pid] += w * toi
    return {p: num[p] / (den[p] + GAR_K_SEC) for p in den}


@dataclass
class Team:
    off: dict[str, float] = field(default_factory=lambda: dict.fromkeys(RATING, 0.0))
    dfn: dict[str, float] = field(default_factory=lambda: dict.fromkeys(RATING, 0.0))
    points: float = 0.0
    games: int = 0
    lineup_base: float | None = None
    last_day: date | None = None
    last_skaters: tuple[int, ...] = ()
    starters: deque[int] = field(default_factory=lambda: deque(maxlen=10))


@dataclass
class State:
    season_id: int | None = None
    teams: dict[str, Team] = field(default_factory=dict)
    mean: dict[str, float] = field(default_factory=lambda: {"xg": 1.9, "goals": 2.8})
    home_edge: dict[str, float] = field(default_factory=lambda: dict.fromkeys(RATING, 0.0))
    goalies: dict[int, tuple[date, float, float]] = field(default_factory=dict)  # xG, goals
    toi: dict[int, float] = field(default_factory=dict)

    def team(self, abbrev: str) -> Team:
        return self.teams.setdefault(abbrev, Team())

    def start_season(self, season_id: int) -> None:
        """Ratings carry over in part, results and lineups start afresh."""
        if self.season_id == season_id:
            return
        self.season_id = season_id
        for t in self.teams.values():
            for m, (_, carry) in RATING.items():
                t.off[m] *= carry
                t.dfn[m] *= carry
            t.points, t.games, t.lineup_base, t.last_day = 0.0, 0, None, None
            t.starters.clear()

    # ------------------------------------------------------------ before a game
    def minutes(self, skaters: Iterable[int]) -> dict[int, float]:
        """Expected seconds per skater; a team's total is always the same."""
        raw = {p: self.toi.get(p, DEFAULT_TOI) for p in skaters}
        total = sum(raw.values())
        return {p: t / total * TEAM_SECONDS for p, t in raw.items()} if total else {}

    def lineup_value(self, skaters: Iterable[int], quality: Mapping[int, float]) -> float:
        return sum(t / 3600.0 * quality.get(p, 0.0) for p, t in self.minutes(skaters).items())

    def goalie_rate(self, goalie: int | None, day: date) -> float:
        got = self.goalies.get(goalie) if goalie is not None else None
        if got is None:
            return 0.0
        fade = 0.5 ** ((day - got[0]).days / GOALIE_HALF_LIFE_DAYS)
        return (got[1] - got[2]) * fade / (got[1] * fade + GOALIE_K)

    def likely_starter(
        self, abbrev: str, day: date, among: Container[int] | None = None
    ) -> int | None:
        """The goalie with most of the last ten starts; the other one the day after.
        `among` leaves out goalies who are no longer with the team."""
        t = self.team(abbrev)
        if not t.starters:
            return None
        order = [
            g for g, _ in Counter(reversed(t.starters)).most_common() if among is None or g in among
        ]
        if not order:
            return None
        yesterday = t.last_day is not None and (day - t.last_day).days == 1
        if yesterday and len(order) > 1 and t.starters[-1] == order[0]:
            return order[1]
        return order[0]

    def features(
        self, day: date, home: str, away: str,
        skaters: tuple[Iterable[int], Iterable[int]], goalies: tuple[int | None, int | None],
        quality: Mapping[int, float], b2b: tuple[bool, bool] | None = None,
    ) -> dict[str, float]:  # fmt: skip
        """`b2b` is given for coming games: the schedule knows of games not yet played."""
        h, a = self.team(home), self.team(away)
        out = {m: (h.off[m] - h.dfn[m]) - (a.off[m] - a.dfn[m]) for m in RATING}
        out["win_pct"] = (h.points + 10) / (h.games + 20) - (a.points + 10) / (a.games + 20)
        vh, va = (self.lineup_value(s, quality) for s in skaters)
        out["lineup"] = vh - va
        out["lineup_change"] = (vh - (vh if h.lineup_base is None else h.lineup_base)) - (
            va - (va if a.lineup_base is None else a.lineup_base)
        )
        out["goalie"] = self.goalie_rate(goalies[0], day) - self.goalie_rate(goalies[1], day)
        for i, (k, t) in enumerate((("b2b_home", h), ("b2b_away", a))):
            out[k] = float(
                b2b[i] if b2b else t.last_day is not None and (day - t.last_day).days == 1
            )
        return out

    # ------------------------------------------------------------ after a game
    def update(self, g: PlayedGame, quality: Mapping[int, float]) -> None:
        h, a = self.team(g.home.team), self.team(g.away.team)
        seen = {"xg": (g.home.xg, g.away.xg), "goals": (g.home.shot_goals, g.away.shot_goals)}
        for m, (step, _) in RATING.items():
            x, y = seen[m]
            if x is None or y is None:
                continue
            mu, edge = self.mean[m], self.home_edge[m]
            eh = x - (mu + edge + h.off[m] + a.dfn[m])
            ea = y - (mu - edge + a.off[m] + h.dfn[m])
            h.off[m] += step * eh
            a.dfn[m] += step * eh
            a.off[m] += step * ea
            h.dfn[m] += step * ea
            self.mean[m] += 0.001 * (eh + ea)
            self.home_edge[m] += 0.001 * (eh - ea)
        won = 0.5 if g.past_regulation else float(g.home.goals > g.away.goals)
        for t, side, other, pts in ((h, g.home, g.away, won), (a, g.away, g.home, 1 - won)):
            t.points += pts
            t.games += 1
            t.last_day = g.day
            if side.skaters:
                v = self.lineup_value(side.skaters, quality)
                base = v if t.lineup_base is None else t.lineup_base
                t.lineup_base = base + BASE_STEP * (v - base)
                t.last_skaters = tuple(side.skaters)
                for p, sec in side.skaters.items():
                    old = self.toi.get(p, sec)
                    self.toi[p] = old + TOI_STEP * (sec - old)
            if side.starter is not None:
                t.starters.append(side.starter)
            total = sum(side.goalies.values())
            if other.xg_all is None or other.shot_goals is None or not total:
                continue
            for p, sec in side.goalies.items():
                if sec <= 0:
                    continue
                d0, x0, g0 = self.goalies.get(p, (g.day, 0.0, 0.0))
                fade = 0.5 ** ((g.day - d0).days / GOALIE_HALF_LIFE_DAYS)
                share = sec / total
                self.goalies[p] = (
                    g.day, x0 * fade + other.xg_all * share, g0 * fade + other.shot_goals * share,
                )  # fmt: skip

    # ------------------------------------------------------------ saved between seasons
    def dump(self) -> dict:
        def r(v: float) -> float:
            return round(v, 4)

        return {
            "season_id": self.season_id,
            "mean": {k: r(v) for k, v in self.mean.items()},
            "home_edge": {k: r(v) for k, v in self.home_edge.items()},
            "teams": {
                k: {"off": {m: r(v) for m, v in t.off.items()},
                    "dfn": {m: r(v) for m, v in t.dfn.items()},
                    "last_skaters": list(t.last_skaters)}
                for k, t in sorted(self.teams.items())
            },
            "goalies": {str(p): [d.isoformat(), r(x), r(g)]
                        for p, (d, x, g) in sorted(self.goalies.items())},
            "toi": {str(p): round(t) for p, t in sorted(self.toi.items())},
        }  # fmt: skip

    @classmethod
    def load(cls, data: dict) -> State:
        s = cls(season_id=data["season_id"], mean=dict(data["mean"]),
                home_edge=dict(data["home_edge"]))  # fmt: skip
        for k, t in data["teams"].items():
            s.teams[k] = Team(
                off=dict(t["off"]), dfn=dict(t["dfn"]), last_skaters=tuple(t["last_skaters"])
            )
        s.goalies = {
            int(p): (date.fromisoformat(d), x, g) for p, (d, x, g) in data["goalies"].items()
        }
        s.toi = {int(p): float(t) for p, t in data["toi"].items()}
        return s


# ---------------------------------------------------------------- the probability
@dataclass(frozen=True)
class Fit:
    intercept: float
    coef: dict[str, float]
    games: int

    def logit(self, x: Mapping[str, float]) -> float:
        return self.intercept + sum(c * x[k] for k, c in self.coef.items())

    def probability(self, x: Mapping[str, float]) -> float:
        return 1.0 / (1.0 + exp(-self.logit(x)))


def fit(
    rows: Sequence[Mapping[str, float]], won: Sequence[int], names: Sequence[str] = FEATURES
) -> Fit:
    """Ridge logistic regression (Newton steps) on standardized features."""
    X = np.array([[r[k] for k in names] for r in rows], dtype=float)
    y = np.asarray(won, dtype=float)
    mean, sd = X.mean(axis=0), X.std(axis=0)
    sd[sd == 0] = 1.0
    Z = np.column_stack([np.ones(len(y)), (X - mean) / sd])
    pen = np.full(Z.shape[1], RIDGE)
    pen[0] = 0.0
    b = np.zeros(Z.shape[1])
    for _ in range(50):
        p = 1.0 / (1.0 + np.exp(-Z @ b))
        step = np.linalg.solve(
            (Z * (p * (1 - p))[:, None]).T @ Z + np.diag(pen), Z.T @ (y - p) - pen * b
        )
        b += step
        if np.abs(step).max() < 1e-9:
            break
    coef = b[1:] / sd
    return Fit(
        float(b[0] - coef @ mean), {k: float(c) for k, c in zip(names, coef, strict=True)}, len(y)
    )


def log_loss(p: float, won: int) -> float:
    return -log(p if won else 1.0 - p)


@dataclass(frozen=True)
class GameModel:
    fit: Fit
    state: State  # at the end of the last fitted season
    test: dict  # walk-forward results, for the page
    shares: dict[int, float]  # home share of 5v5 xG by goal difference (score adjustment)

    def dumps(self) -> str:
        return json.dumps(
            {
                "intercept": round(self.fit.intercept, 5),
                "coef": {k: round(v, 5) for k, v in self.fit.coef.items()},
                "games": self.fit.games,
                "test": self.test,
                "shares": {str(k): round(v, 4) for k, v in self.shares.items()},
                "state": self.state.dump(),
            },
            separators=(",", ":"),
        )

    @classmethod
    def loads(cls, text: str) -> GameModel:
        d = json.loads(text)
        return cls(
            Fit(d["intercept"], d["coef"], d["games"]),
            State.load(d["state"]),
            d["test"],
            {int(k): v for k, v in d["shares"].items()},
        )


@dataclass(frozen=True)
class Shot:
    is_home: bool
    x_goal: float
    goal: bool
    five_on_five: bool
    home_lead: int  # before the shot


def shot_totals(
    shots: Iterable[Shot], shares: Mapping[int, float]
) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """(5v5 xG score adjusted, goals, all xG) for home and away; no empty-net shots."""
    out = [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]
    for s in shots:
        o = out[0 if s.is_home else 1]
        if s.five_on_five:
            p = shares.get(max(-3, min(3, s.home_lead)), 0.5)
            o[0] += s.x_goal * 0.5 / (p if s.is_home else 1.0 - p)
        o[1] += s.goal
        o[2] += s.x_goal
    return tuple(out[0]), tuple(out[1])  # type: ignore[return-value]


def replay(
    games: Iterable[PlayedGame], gar: Mapping[int, Mapping[int, tuple[float, float]]],
    state: State | None = None, before: Callable[[State, PlayedGame], None] | None = None,
) -> tuple[State, list[tuple[PlayedGame, dict[str, float], dict[str, float], bool]]]:  # fmt: skip
    """Walk through finished games in order. For each: the features with the lineup that
    played, and those a morning forecast had (last game's skaters, the likely starter), and
    whether that starter was right. Games without lineups are only used to update.
    `before` is called with the state just before each of the games returned."""
    state = state or State()
    out = []
    quality: dict[int, float] = {}
    for g in games:
        if g.season_id != state.season_id or not quality:
            state.start_season(g.season_id)
            quality = player_quality(gar, g.season_id)
        h, a = g.home, g.away
        if h.skaters and a.skaters and h.starter is not None and a.starter is not None:
            who = (h.team, a.team)
            x = state.features(g.day, *who, (h.skaters, a.skaters), (h.starter, a.starter), quality)
            guess = tuple(state.likely_starter(t, g.day) for t in who)
            last = tuple(state.team(s.team).last_skaters or tuple(s.skaters) for s in (h, a))
            m = state.features(g.day, *who, last, guess, quality)  # type: ignore[arg-type]
            out.append((g, x, m, guess == (h.starter, a.starter)))
            if before is not None:
                before(state, g)
        state.update(g, quality)
    return state, out
