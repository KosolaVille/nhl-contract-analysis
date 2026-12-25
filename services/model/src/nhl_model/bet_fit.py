"""Fits the paper-bet model on past seasons and writes bet_model.json (once a summer, right
after `game-fit`, with the same exports).

    nhl-model bet-fit --export DIR --through 20252026 [--save bet_model.json]

Each test season is predicted by a fit on the seasons before it. Past odds cannot be had for
free, so this tests the chances, not whether a bet would have paid.
"""

from __future__ import annotations

from collections import defaultdict
from math import log, sqrt
from pathlib import Path

import numpy as np

from nhl_model import game_fit
from nhl_model.bet_model import BetModel, fit, total_features
from nhl_model.game_model import fit as fit_winner
from nhl_model.game_model import replay

LINES = (5.5, 6.5)


def _loss(p: float, hit: bool) -> float:
    return -log(p if hit else 1.0 - p)


def run(folder: Path, through: int, save: Path | None = None) -> list[str]:
    games, _ = game_fit.read_games(folder)
    totals: list[dict[str, float]] = []
    _, played = replay(
        games,
        game_fit.read_gar(folder),
        before=lambda s, g: totals.append(total_features(s, g.home.team, g.away.team)),
    )
    rows = [(g, x, m, t) for (g, x, m, _), t in zip(played, totals, strict=True)]
    first = min(g.season_id for g in games)  # only warms up

    def fitted(train: list) -> tuple[BetModel, object]:
        won = [int(g.home.goals > g.away.goals) for g, *_ in train]
        w = fit_winner([x for _, x, _, _ in train], won)
        score = [(g.home.goals, g.away.goals) for g, *_ in train]
        return fit([t for *_, t in train], [w.logit(x) for _, x, _, _ in train], score), w

    lines = ["log loss, lower is better; base = how often it happened in the seasons before"]
    pooled: dict[str, list[float]] = defaultdict(list)
    even: list[tuple[float, bool]] = []
    for season in sorted({g.season_id for g, *_ in rows if g.season_id >= game_fit.FIRST_TEST}):
        train = [r for r in rows if first < r[0].season_id < season]
        model, winner = fitted(train)
        margins = np.array([g.home.goals - g.away.goals for g, *_ in train])
        goals = np.array([g.home.goals + g.away.goals for g, *_ in train])
        # The league's scoring so far, without the two teams.
        league = fit(
            [{**t, "xg": 0.0, "goals": 0.0} for *_, t in train], [0.0] * len(train),
            [(int(k), 0) for k in goals], puck_line=False,
        )  # fmt: skip
        got: dict[str, list[float]] = defaultdict(list)
        test = [r for r in rows if r[0].season_id == season]
        for g, _, m, t in test:
            n, margin = g.home.goals + g.away.goals, g.home.goals - g.away.goals
            p_win = winner.probability(m)
            for line in LINES:
                p = model.total(model.mean_goals(t), line)[0]
                q = league.total(league.mean_goals(t), line)[0]
                got["total"].append(_loss(p, n > line))
                got["total, league only"].append(_loss(q, n > line))
                got["total, base"].append(_loss(float((goals > line).mean()), n > line))
                if line == 5.5 and season <= through:
                    even.append((p, n > line))
            for point, hit, base in (
                (-1.5, margin >= 2, float((margins >= 2).mean())),
                (1.5, margin >= -1, float((margins >= -1).mean())),
            ):
                got["puck line"].append(_loss(model.puck_line(p_win, point), hit))
                got["puck line, base"].append(_loss(base, hit))
        lines.append(
            f"{season} n={len(test)} " + " | ".join(f"{k} {np.mean(v):.4f}" for k, v in got.items())
        )
        if season <= through:
            for k, v in got.items():
                pooled[k] += v
    if pooled:
        lines.append("all: " + " | ".join(f"{k} {np.mean(v):.4f}" for k, v in pooled.items()))
        for a, b in (("total", "total, league only"), ("puck line", "puck line, base")):
            # Two bets on one game are not independent: one number a game.
            d = np.subtract(pooled[a], pooled[b]).reshape(-1, 2).mean(axis=1)
            lines.append(f"{a} - {b}: {d.mean():+.4f} (se {d.std(ddof=1) / sqrt(len(d)):.4f})")
    for lo in (0.0, 0.45, 0.5, 0.55, 0.6, 0.65):
        hi = {0.0: 0.45, 0.65: 1.0}.get(lo, lo + 0.05)
        hits = [(p, y) for p, y in even if lo <= p < hi]
        if hits:
            p, y = np.mean(np.array(hits, dtype=float), axis=0)
            lines.append(f"over 5.5: forecast {p:.3f} came {y:.3f} n={len(hits)}")
    final, _ = fitted([r for r in rows if first < r[0].season_id <= through])
    lines.append(final.dumps())
    if save:
        save.write_text(final.dumps() + "\n", encoding="utf-8")
        lines.append(f"saved {save}")
    return lines
