"""Fits the game model on past seasons and writes game_model.json (once a year, on Ville's
machine: the server holds only the current season's shots).

    nhl-model game-fit --export DIR --through 20252026 [--save game_model.json]

DIR holds gzipped CSV exports: schedule (NHL schedule of past seasons), games (core.game),
teams (core.team), shots (core.moneypuck_shot), shifts (seconds per player and game),
boxscores (NHL box scores, the seasons after the last one in shifts) and gar (model.skater_gar).

Each test season is predicted by a fit on the seasons before it. Seasons after `through`
are a test only: they enter neither the fit nor the saved state.
"""

from __future__ import annotations

import csv
import gzip
import io
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from datetime import date
from math import sqrt
from pathlib import Path

from nhl_model.game_model import (
    FEATURES,
    GameModel,
    PlayedGame,
    Shot,
    Side,
    State,
    fit,
    log_loss,
    replay,
    shot_totals,
)

FIRST_TEST = 20182019
TEAM_ONLY = tuple(f for f in FEATURES if not f.startswith("lineup"))
GOALIE_MIN_GAME_SEC = 3_000


def _rows(path: Path) -> Iterator[dict[str, str]]:
    with gzip.open(path) as raw:
        yield from csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8"))


def _true(v: str) -> bool:
    return v.strip().lower() in ("t", "true", "1")


def _season(game_id: int) -> int:
    y = game_id // 1_000_000
    return y * 10_000 + y + 1


def _shots(folder: Path) -> dict[int, list[Shot]]:
    """Regulation and overtime shots on a goalie, by game. shots2026 replaces its season."""
    out: dict[int, list[Shot]] = defaultdict(list)
    newer = folder / "shots2026.csv.gz"
    for path in [folder / "shots.csv.gz"] + ([newer] if newer.exists() else []):
        for r in _rows(path):
            gid = int(r["game_id"])
            if (path != newer and newer.exists() and gid >= 2026000000) or _true(r["empty_net"]):
                continue
            if int(r["period"]) > 4:
                continue
            out[gid].append(
                Shot(
                    _true(r["is_home"]),
                    float(r["x_goal"]),
                    r["event"] == "GOAL",
                    r["home_skaters"] == "5" and r["away_skaters"] == "5",
                    int(float(r["home_goals"] or 0)) - int(float(r["away_goals"] or 0)),
                )
            )
    return out


def score_shares(shots: dict[int, list[Shot]], before: int) -> dict[int, float]:
    """The home team's share of 5v5 expected goals at each goal difference."""
    home: Counter[int] = Counter()
    both: Counter[int] = Counter()
    for gid, game in shots.items():
        if _season(gid) >= before:
            continue
        for s in game:
            if s.five_on_five:
                k = max(-3, min(3, s.home_lead))
                both[k] += s.x_goal
                home[k] += s.x_goal * s.is_home
    return {k: home[k] / both[k] for k in sorted(both)}


def _lineups(folder: Path) -> tuple[dict, dict, dict]:
    """(game, team id) -> skaters, goalies (seconds) and the starter."""
    rows = [
        (int(r["game_id"]), int(r["player_id"]), int(r["team_id"]), float(r["toi"]),
         int(r["shifts"]), int(r["first_sec"]))
        for r in _rows(folder / "shifts.csv.gz")
    ]  # fmt: skip
    longest: Counter[int] = Counter()
    n_shifts: dict[int, list[int]] = defaultdict(list)
    for _, pid, _, toi, n, _ in rows:
        longest[pid] = max(longest[pid], toi)
        n_shifts[pid].append(n)
    # goalies stay on: many minutes in a handful of shifts
    goalies = {
        p for p, ns in n_shifts.items() if sorted(ns)[len(ns) // 2] <= 6 and longest[p] > 1200
    }
    skaters: dict = defaultdict(dict)
    keepers: dict = defaultdict(dict)
    first: dict = {}
    boxes = folder / "boxscores.csv.gz"
    boxed = set()
    starters: dict = {}
    if boxes.exists():
        for r in _rows(boxes):
            key = (int(r["game_id"]), int(r["team_id"]))
            boxed.add(key[0])
            pid, toi = int(r["player_id"]), float(r["toi_sec"] or 0)
            if r["position"] == "G":
                keepers[key][pid] = toi
                if _true(r["starter"]):
                    starters[key] = pid
            else:
                skaters[key][pid] = toi
    for gid, pid, tid, toi, _, start in rows:
        if gid in boxed:
            continue
        key = (gid, tid)
        if pid not in goalies:
            skaters[key][pid] = toi
            continue
        keepers[key][pid] = toi
        if key not in first or (start, -toi) < first[key]:
            first[key] = (start, -toi)
            starters[key] = pid
    return skaters, keepers, starters


def read_games(folder: Path) -> tuple[list[PlayedGame], dict[int, float]]:
    ids = {
        r["team_abbrev"].strip(): int(r["nhl_team_id"])
        for r in _rows(folder / "teams.csv.gz")
        if r["nhl_team_id"]
    }
    listed = []
    for r in _rows(folder / "schedule.csv.gz"):
        listed.append(
            (r["game_date"], r["start_time_utc"], int(r["game_id"]), int(r["season_id"]),
             r["home_abbrev"], int(r["home_team_id"]), r["away_abbrev"], int(r["away_team_id"]),
             int(r["home_score"]), int(r["away_score"]), r["last_period_type"])
        )  # fmt: skip
    have = {x[2] for x in listed}
    for r in _rows(folder / "games.csv.gz"):
        if r["game_type"] != "2" or r["game_state"] not in ("OFF", "FINAL"):
            continue
        if int(r["game_id"]) in have:
            continue
        h, a = r["home_team"].strip(), r["away_team"].strip()
        listed.append(
            (r["game_date"], r["start_time_utc"], int(r["game_id"]), int(r["season_id"]),
             h, ids[h], a, ids[a], int(r["home_score"]), int(r["away_score"]),
             r["last_period_type"])
        )  # fmt: skip
    shots = _shots(folder)
    shares = score_shares(shots, FIRST_TEST)
    skaters, keepers, starters = _lineups(folder)
    games = []
    for day, _, gid, season, h, hid, a, aid, hs, as_, last in sorted(listed):
        sides = []
        got = shot_totals(shots[gid], shares) if gid in shots else None
        for i, (team, tid, score) in enumerate(((h, hid, hs), (a, aid, as_))):
            key = (gid, tid)
            on = skaters.get(key, {})
            xg, goals, xg_all = got[i] if got else (None, None, None)
            sides.append(
                Side(team, score, xg, goals, xg_all, on if len(on) >= 16 else {},
                     keepers.get(key, {}), starters.get(key))
            )  # fmt: skip
        games.append(
            PlayedGame(gid, season, date.fromisoformat(day), sides[0], sides[1], last != "REG")
        )
    return games, shares


def read_gar(folder: Path) -> dict[int, dict[int, tuple[float, float]]]:
    out: dict[int, dict[int, tuple[float, float]]] = defaultdict(dict)
    for r in _rows(folder / "gar.csv.gz"):
        out[int(r["season_id"])][int(r["player_id"])] = (float(r["gar"]), float(r["toi_sec"]))
    return out


def _mean_se(xs: Sequence[float]) -> tuple[float, float]:
    n = len(xs)
    m = sum(xs) / n
    return m, sqrt(sum((x - m) ** 2 for x in xs) / (n - 1) / n)


def walk_forward(rows: list, through: int) -> tuple[dict, list[str]]:
    """Per test season: log loss and winners picked, for the full model with the lineup that
    played, the same with the morning's guess, and the team numbers alone."""
    seasons = sorted({g.season_id for g, *_ in rows})
    seasons = [s for s in seasons if s > seasons[0]]  # the first season only warms up
    table: list[dict] = []
    lines = []
    pooled: list[tuple[float, int]] = []
    totals: dict[str, list[float]] = defaultdict(list)
    for t in [s for s in seasons if s >= FIRST_TEST]:
        train = [r for r in rows if seasons[0] <= r[0].season_id < t]
        test = [r for r in rows if r[0].season_id == t]
        y = [int(g.home.goals > g.away.goals) for g, *_ in train]
        full = fit([x for _, x, _, _ in train], y)
        team = fit([x for _, x, _, _ in train], y, TEAM_ONLY)
        home = sum(y) / len(y)
        loss: dict[str, list[float]] = defaultdict(list)
        hits: Counter[str] = Counter()
        for g, x, m, right in test:
            won = int(g.home.goals > g.away.goals)
            ps = {
                "model": full.probability(x),
                "morning": full.probability(m),
                "team_only": team.probability(x),
                "home_only": home,
            }
            for k, p in ps.items():
                loss[k].append(log_loss(p, won))
                hits[k] += (p > 0.5) == bool(won)
            hits["starter"] += right
            if t <= through:
                pooled.append((ps["model"], won))
        n = len(test)
        row = {"season_id": t, "games": n}
        for k, v in loss.items():
            row[k] = round(sum(v) / n, 4)
            row[k + "_hit"] = round(hits[k] / n, 4)
        row["starters_right"] = round(hits["starter"] / n, 3)
        d, se = _mean_se([a - b for a, b in zip(loss["model"], loss["team_only"], strict=True)])
        dm, sem = _mean_se([a - b for a, b in zip(loss["morning"], loss["team_only"], strict=True)])
        lines.append(
            f"{t} n={n} home {row['home_only']:.4f} team {row['team_only']:.4f} "
            f"model {row['model']:.4f} morning {row['morning']:.4f} | "
            f"model-team {d:+.4f} (se {se:.4f}) morning-team {dm:+.4f} (se {sem:.4f}) | "
            f"right: team {row['team_only_hit']:.3f} model {row['model_hit']:.3f} "
            f"morning {row['morning_hit']:.3f} | both starters guessed {row['starters_right']:.2f}"
        )
        table.append(row)
        if t <= through:
            for k, v in loss.items():
                totals[k] += v
    if totals:
        d, se = _mean_se([a - b for a, b in zip(totals["model"], totals["team_only"], strict=True)])
        lines.append(
            "all to "
            + str(through)
            + ": "
            + " ".join(f"{k} {sum(v) / len(v):.5f}" for k, v in totals.items())
            + f" | model-team {d:+.5f} (se {se:.5f})"
        )
    bins = []
    for lo in (0.0, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7):
        hi = {0.0: 0.35, 0.7: 1.01}.get(lo, lo + 0.05)
        got = [(p, w) for p, w in pooled if lo <= p < hi]
        if got:
            bins.append(
                {"low": lo, "high": min(hi, 1.0), "games": len(got),
                 "forecast": round(sum(p for p, _ in got) / len(got), 3),
                 "won": round(sum(w for _, w in got) / len(got), 3)}
            )  # fmt: skip
    lines += [f"forecast {b['forecast']:.3f} won {b['won']:.3f} n={b['games']}" for b in bins]
    return {"seasons": table, "calibration": bins}, lines


def run(folder: Path, through: int, save: Path | None = None) -> list[str]:
    games, shares = read_games(folder)
    gar = read_gar(folder)
    _, rows = replay(games, gar)
    test, lines = walk_forward(rows, through)
    first = min(g.season_id for g in games)
    used = [r for r in rows if first < r[0].season_id <= through]
    final = fit([x for _, x, _, _ in used], [int(g.home.goals > g.away.goals) for g, *_ in used])
    state, _ = replay([g for g in games if g.season_id <= through], gar, State())
    # Only those who played in the last season: the file stays small, and anyone else starts anew.
    last = [side for g in games if g.season_id == through for side in (g.home, g.away)]
    on = {p for side in last for p in side.skaters}
    keepers = {p for side in last for p in side.goalies}
    state.toi = {p: t for p, t in state.toi.items() if p in on}
    state.goalies = {p: v for p, v in state.goalies.items() if p in keepers}
    model = GameModel(final, state, test, shares)
    lines.append(f"fit on {final.games} games: intercept {final.intercept:.4f} "
                 + " ".join(f"{k} {v:.4f}" for k, v in final.coef.items()))  # fmt: skip
    lines.append("score shares " + str({k: round(v, 3) for k, v in shares.items()}))
    if save:
        save.write_text(model.dumps() + "\n", encoding="utf-8")
        lines.append(f"saved {save} ({save.stat().st_size} bytes)")
    return lines


if __name__ == "__main__":
    import sys

    out = Path(sys.argv[3]) if len(sys.argv) > 3 else None
    print("\n".join(run(Path(sys.argv[1]), int(sys.argv[2]), out)))
