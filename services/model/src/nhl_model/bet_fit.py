"""Fits and tests the bet models on past seasons (once a summer, after `game-fit`, with the
same exports): total goals, the game simulation and players' shots on goal.

    nhl-model bet-fit --export DIR --through 20252026 [--save bet_model.json]

Each test season is predicted by a fit on the seasons before it, from what was known in the
morning: last game's lineup, the likely starter, the usual ice times. Seasons after `through`
are not fitted on, but the inputs were chosen with 2026-27 in sight. No bookmaker's odds are used here: this shows that the chances are sound,
not that they beat a bookmaker.
"""

from __future__ import annotations

import csv
import gzip
import io
import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from nhl_model import game_sim, player_shots
from nhl_model.game_fit import FIRST_TEST, _mean_se, read_games, read_gar
from nhl_model.game_model import PlayedGame, State, fit, replay
from nhl_model.game_sim import Tempo
from nhl_model.loglinear import LogLinear, fit_poisson
from nhl_model.player_shots import Night, ShotState

SHOT_LINES = (1.5, 2.5, 3.5)
NEAR = 0.9  # a line is tested on players whose average is this close, as a bookmaker sets it
MIN_USUAL_MINUTES = 12.0


@dataclass
class Shots:
    """What the shot files say of one game."""

    goals: list[tuple[int, bool]] = field(default_factory=list)  # regulation: second, home
    team: list[int] = field(default_factory=lambda: [0, 0])  # shots on goal, home and away
    player: dict[int, list[int]] = field(default_factory=lambda: defaultdict(lambda: [0, 0]))


def read_shots(folder: Path) -> dict[int, Shots]:
    """shots2026 replaces its season, as in game_fit. No shootouts."""
    out: dict[int, Shots] = defaultdict(Shots)
    newer = folder / "shots2026.csv.gz"
    for path in [folder / "shots.csv.gz"] + ([newer] if newer.exists() else []):
        with gzip.open(path) as raw:
            rows = csv.reader(io.TextIOWrapper(raw, encoding="utf-8"))
            at = {k: i for i, k in enumerate(next(rows))}
            gid, period, sec, event, home, who = (
                at[k] for k in ("game_id", "period", "game_sec", "event", "is_home", "shooter_id")
            )
            for r in rows:
                g = int(r[gid])
                if path != newer and newer.exists() and g >= 2026000000:
                    continue
                if int(r[period]) > 4:
                    continue
                s, on = out[g], r[event] != "MISS"
                is_home = r[home].lower() in ("t", "true", "1")
                s.team[0 if is_home else 1] += on
                if r[event] == "GOAL" and int(r[period]) <= 3:
                    s.goals.append((int(r[sec]), is_home))
                if r[who]:
                    p = s.player[int(r[who])]
                    p[0] += on
                    p[1] += 1
    for s in out.values():
        s.goals.sort()
    return out


# ------------------------------------------------------------------------ the games
@dataclass(frozen=True)
class GameRow:
    game: PlayedGame
    x: dict[str, float]  # the winner model's features with the lineup that played
    morning: dict[str, float]  # the same as known in the morning
    total: list[float]  # TOTAL_FEATURES
    goals: list[tuple[int, bool]]

    @property
    def regulation(self) -> tuple[int, int]:
        home = sum(h for _, h in self.goals)
        return home, len(self.goals) - home


def total_features(state: State, home: str, away: str) -> list[float]:
    h, a = state.team(home), state.team(away)
    both = [h.off[m] + h.dfn[m] + a.off[m] + a.dfn[m] for m in ("xg", "goals")]
    return [state.mean["goals"], *both]


def game_rows(games: list[PlayedGame], gar: dict, shots: dict[int, Shots]) -> list[GameRow]:
    """Games whose goals in the shot file agree with the result (nearly all)."""
    totals: dict[int, list[float]] = {}

    def note(state: State, g: PlayedGame) -> None:
        totals[g.game_id] = total_features(state, g.home.team, g.away.team)

    _, rows = replay(games, gar, before=note)
    out = []
    for g, x, m, _ in rows:
        if g.game_id not in shots:
            continue
        row = GameRow(g, x, m, totals[g.game_id], shots[g.game_id].goals)
        h, a = row.regulation
        final = (g.home.goals, g.away.goals)
        if (h == a) if g.past_regulation else (h, a) == final:
            out.append(row)
    return out


@dataclass(frozen=True)
class GameBets:
    total: LogLinear
    tempo: Tempo

    def solve(self, home_win: np.ndarray, rows: list[GameRow]) -> tuple[np.ndarray, np.ndarray]:
        goals = [
            self.total.mean(dict(zip(game_sim.TOTAL_FEATURES, r.total, strict=True))) for r in rows
        ]
        return game_sim.solve(home_win, np.array(goals), self.tempo)


def fit_games(rows: list[GameRow]) -> GameBets:
    goals = np.array([r.game.home.goals + r.game.away.goals for r in rows], dtype=float)
    total = fit_poisson(np.array([r.total for r in rows]), goals, game_sim.TOTAL_FEATURES)
    factor = game_sim.count_tempo([r.goals for r in rows])
    # Overtime is close to a coin toss. How much the better team's edge counts is fitted on the
    # two scoring rates, and `solve` needs an overtime to find those: hence a neutral start.
    won = [int(r.game.home.goals > r.game.away.goals) for r in rows]
    winner = fit([r.x for r in rows], won)
    p = np.array([winner.probability(r.x) for r in rows])
    neutral = GameBets(total, Tempo(factor, (0.0, 0.0)))
    home, away = neutral.solve(p, rows)
    late = np.array([r.game.past_regulation for r in rows])
    ot = _logistic(np.log(home / away)[late], np.array(won, dtype=float)[late])
    return GameBets(total, Tempo(factor, ot))


def _logistic(z: np.ndarray, y: np.ndarray, ridge: float = 5.0) -> tuple[float, float]:
    X = np.column_stack([np.ones(len(z)), z])
    pen = np.array([0.0, ridge])
    b = np.zeros(2)
    for _ in range(50):
        p = 1.0 / (1.0 + np.exp(-X @ b))
        hess = (X * (p * (1 - p))[:, None]).T @ X + np.diag(pen)
        step = np.linalg.solve(hess, X.T @ (y - p) - pen * b)
        b += step
        if np.abs(step).max() < 1e-9:
            break
    return float(b[0]), float(b[1])


def _loss(p: np.ndarray, y: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -np.log(np.where(y, p, 1 - p))


def check_games(
    train: list[GameRow], test: list[GameRow]
) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """market -> (log loss of each bet, the same without knowing the teams). The second is the
    past frequency; for goals, two average teams at the league's scoring of that day, because
    scoring has gone up and a past frequency would be too easy to beat."""
    bets = fit_games(train)
    winner = fit([r.x for r in train], [int(r.game.home.goals > r.game.away.goals) for r in train])
    p = np.array([winner.probability(r.morning) for r in test])
    played = game_sim.play(*bets.solve(p, test), bets.tempo)
    league = fit_poisson(
        np.array([r.total[:1] for r in train]),
        np.array([r.game.home.goals + r.game.away.goals for r in train], dtype=float),
        game_sim.TOTAL_FEATURES[:1],
    )
    usual = np.array([league.mean({"league": r.total[0]}) for r in test])
    home = float(np.mean([r.game.home.goals > r.game.away.goals for r in train]))
    average = game_sim.play(
        *game_sim.solve(np.full(len(test), home), usual, bets.tempo), bets.tempo
    )

    def results(rows: list[GameRow]) -> dict[str, np.ndarray]:
        final = np.array([(r.game.home.goals, r.game.away.goals) for r in rows])
        reg = np.array([r.regulation for r in rows])
        first = np.array([sum(s <= 1200 for s, _ in r.goals) for r in rows])
        d, t = final[:, 0] - final[:, 1], final.sum(axis=1)
        return {
            "winner": np.column_stack([d > 0]),
            "puck line": np.column_stack([d >= 2, d <= -2]),
            "total 5.5, 6.5": np.column_stack([t > 5.5, t > 6.5]),
            "team goals 2.5": reg > 2.5,
            "first period 1.5": np.column_stack([first > 1.5]),
            "level after 60 min": np.column_stack([reg[:, 0] == reg[:, 1]]),
        }

    def goal_bets(games: list[game_sim.Played]) -> dict[str, np.ndarray]:
        return {
            "total 5.5, 6.5": np.array([[g.over(5.5)[0], g.over(6.5)[0]] for g in games]),
            "team goals 2.5": np.array([g.team_over(2.5) for g in games]),
            "first period 1.5": np.array([[g.first_period_over(1.5)] for g in games]),
        }

    chance = {
        "winner": np.array([[g.home_win] for g in played]),
        "puck line": np.array([g.margin(2) for g in played]),
        "level after 60 min": np.array([[g.level] for g in played]),
        **goal_bets(played),
    }
    now = results(test)
    plain = {k: np.broadcast_to(v.mean(axis=0), now[k].shape) for k, v in results(train).items()}
    plain |= goal_bets(average)
    return {
        k: (_loss(p, now[k]).mean(axis=1), _loss(plain[k], now[k]).mean(axis=1))
        for k, p in chance.items()
    }


# ------------------------------------------------------------------------ the players
@dataclass(frozen=True)
class ShotTable:
    season: np.ndarray
    x: np.ndarray  # player_shots.FEATURES
    shots: np.ndarray
    average: np.ndarray  # his mean of the last 80 games or so
    minutes: np.ndarray  # his usual ice time


def shot_table(games: list[PlayedGame], shots: dict[int, Shots]) -> tuple[ShotTable, ShotState]:
    """Every skater's games, and the state after the last one."""
    state = ShotState()
    rows = []
    for g in games:
        got = shots.get(g.game_id)
        if got is None:
            continue
        state.start_season(g.season_id)
        sides = ((g.home, g.away, True), (g.away, g.home, False))
        for me, op, home in sides:
            for p in me.skaters:
                x = state.features(p, home, op.team)
                if x is not None:
                    s = state.players[p]
                    average = (s[1, 2] + 1.6) / (s[3, 2] + 1.0)
                    shot = got.player.get(p, (0, 0))[0]
                    rows.append((g.season_id, shot, average, s[0, 1] / s[3, 1], *x))
        for i, (me, op, _) in enumerate(sides):
            nights = {
                p: Night(sec / 60.0, *got.player.get(p, (0, 0))) for p, sec in me.skaters.items()
            }
            state.update(me.team, op.team, nights, got.team[i])
    t = np.array(rows)
    return ShotTable(t[:, 0].astype(int), t[:, 4:], t[:, 1], t[:, 2], t[:, 3]), state


def check_shots(table: ShotTable, season: int) -> tuple[np.ndarray, np.ndarray, list[tuple]]:
    """Log loss of the model and of the player's average, and the model's chances."""
    train = table.season < season
    test = (table.season == season) & (table.minutes > MIN_USUAL_MINUTES)
    model = fit_poisson(table.x[train], table.shots[train], player_shots.FEATURES)
    coef = np.array([model.coef[k] for k in player_shots.FEATURES])
    mean = np.exp(model.intercept + table.x[test] @ coef)
    average, came = table.average[test], table.shots[test]
    ours, plain, chances = [], [], []
    for line in SHOT_LINES:
        near = np.abs(average - line) < NEAR
        y = came[near] > line
        p, q = player_shots.over(mean[near], line), player_shots.over(average[near], line)
        ours.append(_loss(p, y))
        plain.append(_loss(q, y))
        chances += zip(p.tolist(), y.tolist(), strict=True)
    return np.concatenate(ours), np.concatenate(plain), chances


# ------------------------------------------------------------------------ all of it
def run(folder: Path, through: int, save: Path | None = None) -> list[str]:
    games, _ = read_games(folder)
    shots = read_shots(folder)
    rows = game_rows(games, read_gar(folder), shots)
    table, _ = shot_table(games, shots)
    first = min(g.season_id for g in games)
    seasons = sorted({r.game.season_id for r in rows} - {first})
    pooled: dict[str, list[tuple[np.ndarray, np.ndarray]]] = defaultdict(list)
    lines = ["log loss of the model | without knowing the teams (players: of their own average)"]
    chances = []
    for t in [s for s in seasons if s >= FIRST_TEST]:
        train = [r for r in rows if first < r.game.season_id < t]
        got = check_games(train, [r for r in rows if r.game.season_id == t])
        ours, plain, seen = check_shots(table, t)
        got["player shots"] = (ours, plain)
        lines.append(f"{t} " + " | ".join(f"{k} {a.mean():.4f} {b.mean():.4f}" for k, (a, b) in got.items()))  # fmt: skip
        if t <= through:
            chances += seen
            for k, v in got.items():
                pooled[k].append(v)
    lines.append(f"all to {through}")
    for k, v in pooled.items():
        a, b = (np.concatenate(z) for z in zip(*v, strict=True))
        d, se = _mean_se((b - a).tolist())
        lines.append(f"  {k}: {a.mean():.4f} | {b.mean():.4f}, better by {d:.4f} (se {se:.4f}), n={len(a)}")  # fmt: skip
    p, y = (np.array(z, dtype=float) for z in zip(*chances, strict=True))
    lines.append("player shots, chance given and how often it came")
    for lo in np.arange(0.1, 0.8, 0.1):
        on = (p >= lo) & (p < lo + 0.1)
        if on.any():
            lines.append(f"  {p[on].mean():.3f} {y[on].mean():.3f} n={int(on.sum())}")

    final = fit_games([r for r in rows if first < r.game.season_id <= through])
    past = table.season <= through
    model = fit_poisson(table.x[past], table.shots[past], player_shots.FEATURES)
    lines.append(f"overtime {final.tempo.overtime[0]:.3f} {final.tempo.overtime[1]:.3f}")
    lines += ["  " + " ".join(f"{v:5.2f}" for v in row) for row in final.tempo.factor]
    if save:
        _, state = shot_table([g for g in games if g.season_id <= through], shots)
        last = [s for g in games if g.season_id == through for s in (g.home, g.away)]
        save.write_text(
            json.dumps(
                {
                    "total": final.total.dump(),
                    "tempo": np.round(final.tempo.factor, 4).tolist(),
                    "overtime": [round(v, 5) for v in final.tempo.overtime],
                    "shots": model.dump(),
                    "state": state.dump({p for s in last for p in s.skaters}),
                },
                separators=(",", ":"),
            )
            + "\n",
            encoding="utf-8",
        )
        lines.append(f"saved {save} ({save.stat().st_size} bytes)")
    return lines
