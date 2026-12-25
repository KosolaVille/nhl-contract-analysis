"""Tests the playoff chances on past seasons (once a year, with the same exports as game-fit).

    nhl-model playoff-test --export DIR

On a given day of a past season every team's strength is frozen, with a game model fitted only
on the seasons before. Three questions:

1. games: do the frozen strengths still hold for the games left (slope 1 = yes), and does a
   later change of lineup move the results as much as the model says (lineup slope)?
2. spread: how far do teams end up from their strength, beyond the luck of single games?
3. playoffs: of the teams given a 30% chance, did 30% make it?
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date
from math import exp, log
from pathlib import Path

import numpy as np

from nhl_model.game_fit import FIRST_TEST, read_games, read_gar
from nhl_model.game_model import (
    Fit,
    PlayedGame,
    State,
    fit,
    player_quality,
    replay,
)
from nhl_model.playoffs import (
    Fixture,
    Record,
    form,
    goalie_rate,
    qualified,
    record_after,
    simulate,
)
from nhl_model.season_outlook import CHANCES, SPREAD

CUTOFFS = {"12-25": "Christmas", "01-25": "late January", "03-01": "trade deadline"}
# Cut short, or played in other divisions: only questions 1 and 2.
ODD_SEASONS = {20192020, 20202021}
RUNS = 4000

ATLANTIC = ("BOS", "BUF", "DET", "FLA", "MTL", "OTT", "TBL", "TOR")
METRO = ("CAR", "CBJ", "NJD", "NYI", "NYR", "PHI", "PIT", "WSH")
CENTRAL = ("CHI", "COL", "DAL", "MIN", "NSH", "STL", "UTA", "WPG")
PACIFIC = ("ANA", "CGY", "EDM", "LAK", "SEA", "SJS", "VAN", "VGK")


def groups(season_id: int) -> dict[str, tuple[str, str]]:
    out = {
        t: (conference, division)
        for conference, division, teams in (
            ("E", "A", ATLANTIC), ("E", "M", METRO), ("W", "C", CENTRAL), ("W", "P", PACIFIC),
        )
        for t in teams
    }  # fmt: skip
    out["ARI"] = ("W", "P" if season_id < 20212022 else "C")
    return out


@dataclass(frozen=True)
class Later:
    """One game after the cutoff, seen with the strengths of the cutoff day."""

    season_id: int
    cutoff: str
    days: int  # after the cutoff
    ice: float  # intercept and rest
    form: float  # home minus away, log-odds, by cause
    lineup: float
    goalie: float
    moved: float  # what the lineup model says the later lineups changed
    won: int
    home: str
    away: str


def strength(
    state: State, model: Fit, team: str, day, quality, usual: bool
) -> tuple[float, float, float, float]:
    """(form, lineup, goalie, lineup value) in log-odds. `usual`: the season's average lineup
    instead of the last one; the goalie weighted by the last ten starts."""
    t, c = state.team(team), model.coef
    last = state.lineup_value(t.last_skaters, quality)
    base = last if t.lineup_base is None else t.lineup_base
    v = base if usual else last
    starts = Counter(t.starters)
    rate = goalie_rate({g: state.goalie_rate(g, day) for g in starts}, starts)
    return (
        form(state, model, team),
        c["lineup"] * v + c["lineup_change"] * (v - base),
        c["goalie"] * rate,
        v,
    )


def quality_error(gar, seasons: Sequence[int]) -> tuple[float, float]:
    """How far a skater's GAR per hour ends up from the estimate made before the season:
    variance = own + noise / hours. The second part is the luck of one season; the first is
    what the estimate itself misses. Returns (own as a standard deviation, noise)."""
    X, y, w = [], [], []
    for season in seasons:
        before = player_quality(gar, season)
        for p, (g, toi) in gar.get(season, {}).items():
            hours = toi / 3600
            if hours >= 5 and p in before:
                X.append([1.0, 1 / hours])
                y.append((g / hours - before[p]) ** 2)
                w.append(hours)
    root = np.sqrt(np.array(w))
    b, *_ = np.linalg.lstsq(np.array(X) * root[:, None], np.array(y) * root, rcond=None)
    return max(0.0, float(b[0])) ** 0.5, float(b[1])


def held_key(r: Record, games: int) -> float:
    """Orders teams on a day of the season: points per game, regulation wins, ROW."""
    return round(r.points / max(1, games), 6) * 1e8 + r.reg_wins * 1e2 + r.row


def goalie_error(rates: Sequence[tuple[float, float, float]]) -> tuple[float, float]:
    """The same for a goalie's rate. `rates`: (estimate, expected goals faced later, goals)."""
    x = np.array([[1.0, 1 / xg] for _, xg, _ in rates])
    y = np.array([((xg - g) / xg - est) ** 2 for est, xg, g in rates])
    root = np.sqrt(np.array([xg for _, xg, _ in rates]))
    b, *_ = np.linalg.lstsq(x * root[:, None], y * root, rcond=None)
    return max(0.0, float(b[0])) ** 0.5, float(b[1])


def offset_fit(
    offset: np.ndarray, X: np.ndarray, y: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Logistic regression with an offset: coefficients, standard errors, covariance."""
    b = np.zeros(X.shape[1])
    for _ in range(50):
        p = 1 / (1 + np.exp(-(offset + X @ b)))
        H = (X * (p * (1 - p))[:, None]).T @ X
        step = np.linalg.solve(H, X.T @ (y - p))
        b += step
        if np.abs(step).max() < 1e-10:
            break
    cov = np.linalg.inv(H)
    return b, np.sqrt(np.diag(cov)), cov


def spread(later: Sequence[Later], slope: float = 1.0) -> float:
    """Standard deviation, in log-odds, of teams around their strength for the games left:
    how much more their results vary than single games explain (method of moments)."""
    got: dict = defaultdict(lambda: [0.0, 0.0])
    for g in later:
        p = 1 / (1 + exp(-(g.ice + slope * (g.form + g.lineup + g.goalie))))
        for team, sign in ((g.home, 1), (g.away, -1)):
            x = got[(g.season_id, g.cutoff, team)]
            x[0] += sign * (g.won - p)
            x[1] += p * (1 - p)
    extra = sum(r * r - v for r, v in got.values())
    return max(0.0, extra / sum(v * v for _, v in got.values())) ** 0.5


def run(folder: Path, log_line: Callable[[str], None] = print) -> list[str]:
    games, _ = read_games(folder)
    gar = read_gar(folder)
    _, rows = replay(games, gar)
    first = min(g.season_id for g in games)
    last = max(g.season_id for g in games)
    by_season: dict[int, list[PlayedGame]] = defaultdict(list)
    for g in games:
        by_season[g.season_id].append(g)

    later: dict[bool, list[Later]] = {True: [], False: []}
    boards = []  # (season, cutoff, records, fixtures by usual, strengths by usual, who made it)
    played: dict[tuple[int, str, str], int] = {}
    keepers: list[tuple[float, float, float]] = []
    state = State()
    for season in sorted(by_season):
        quality = player_quality(gar, season)
        state.start_season(season)
        plan = by_season[season]
        train = [r for r in rows if first < r[0].season_id < season]
        # The season at hand is not finished: nothing to compare with.
        model = (
            fit([x for _, x, _, _ in train], [int(g.home.goals > g.away.goals) for g, *_ in train])
            if season >= FIRST_TEST and plan[-1].day >= date(season // 10_000 + 1, 4, 1)
            else None
        )
        records: dict[str, Record] = {t: Record() for g in plan for t in (g.home.team, g.away.team)}
        final = dict(records)
        for g in plan:
            record_after(final, g)
        y0 = season // 10_000
        # 2020-21 began in January: no cutoff before its first game.
        due = {
            k: v
            for k, v in CUTOFFS.items()
            if model and plan[0].day.isoformat() < f"{y0 if k > '08' else y0 + 1}-{k}"
        }
        for i, g in enumerate(plan):
            for mmdd in list(due):
                day = f"{y0 if mmdd > '08' else y0 + 1}-{mmdd}"
                if g.day.isoformat() < day or state.team(g.home.team).games < 10:
                    continue
                del due[mmdd]
                rest = plan[i:]
                played_days = {(t, x.day) for x in plan for t in (x.home.team, x.away.team)}
                board = {}
                for usual in later:
                    s = {t: strength(state, model, t, g.day, quality, usual) for t in records}
                    fixtures = []
                    for x in rest:
                        h, a = x.home.team, x.away.team
                        ice = model.intercept + sum(
                            model.coef[k]
                            * ((t, x.day.fromordinal(x.day.toordinal() - 1)) in played_days)
                            for k, t in (("b2b_home", h), ("b2b_away", a))
                        )
                        fixtures.append(Fixture(h, a, ice))
                        moved = 0.0
                        both = model.coef["lineup"] + model.coef["lineup_change"]
                        if x.home.skaters and x.away.skaters:
                            moved = both * (
                                state.lineup_value(x.home.skaters, quality) - s[h][3]
                                - state.lineup_value(x.away.skaters, quality) + s[a][3]
                            )  # fmt: skip
                        d = [s[h][k] - s[a][k] for k in range(3)]
                        later[usual].append(
                            Later(season, mmdd, (x.day - g.day).days, ice, *d, moved,
                                  int(x.home.goals > x.away.goals), h, a)
                        )  # fmt: skip
                    board[usual] = (fixtures, {t: sum(v[:3]) for t, v in s.items()})
                if mmdd == "12-25":
                    faced: dict[int, list[float]] = defaultdict(lambda: [0.0, 0.0])
                    for x in rest:
                        for me, other in ((x.home, x.away), (x.away, x.home)):
                            total = sum(me.goalies.values())
                            if not total or other.xg_all is None or other.shot_goals is None:
                                continue
                            for p, sec in me.goalies.items():
                                faced[p][0] += other.xg_all * sec / total
                                faced[p][1] += other.shot_goals * sec / total
                    keepers += [
                        (state.goalie_rate(p, g.day), xg, goals)
                        for p, (xg, goals) in faced.items()
                        if xg >= 15 and p in state.goalies
                    ]
                played |= {(season, mmdd, t): state.team(t).games for t in records}
                boards.append((season, mmdd, dict(records), board, final))
            state.update(g, quality)
            record_after(records, g)

    lines = []

    def say(text: str) -> None:
        lines.append(text)
        log_line(text)

    finished = [g for g in games if g.season_id >= FIRST_TEST]
    ot = [g for g in finished if g.past_regulation]
    say(f"past regulation {len(ot) / len(finished):.4f} of {len(finished)}")
    own, noise = quality_error(gar, [s for s in by_season if first < s < last])
    say(f"GAR per hour: estimate off by {own:.3f} (sd), one season's luck {noise:.2f} / hours")
    own, noise = goalie_error(keepers)
    say(f"goalie rate: off by {own:.3f} (sd), luck {noise:.2f} / xG faced, n={len(keepers)}")
    # The model's own weights: all lineups that played, home minus away, ice time and form beside.
    used = [(x, int(g.home.goals > g.away.goals)) for g, x, _, _ in rows if g.season_id > first]
    X = np.array(
        [[1.0, x["xg"], x["goals"], x["win_pct"], x["lineup"], x["lineup_change"], x["goalie"]]
         for x, _ in used]
    )  # fmt: skip
    b, _, cov = offset_fit(np.zeros(len(X)), X, np.array([w for _, w in used], dtype=float))
    both = (b[4] + b[5], (cov[4, 4] + cov[5, 5] + 2 * cov[4, 5]) ** 0.5)
    say(
        f"in games, no ridge: lineup + change {both[0]:.3f} (se {both[1]:.3f}), "
        f"goalie {b[6]:.3f} (se {cov[6, 6] ** 0.5:.3f})"
    )
    # Who wins past regulation.
    got = [(g, x) for g, x, _, _ in rows if g.past_regulation and g.season_id >= FIRST_TEST]
    final_fit = fit([x for x, _ in used], [w for _, w in used])
    edge = np.array([final_fit.logit(x) for _, x in got])
    won = np.array([int(g.home.goals > g.away.goals) for g, _ in got], dtype=float)
    b, se, _ = offset_fit(np.zeros(len(got)), np.column_stack([np.ones(len(got)), edge]), won)
    say(f"past regulation: slope on the edge {b[1]:.2f} (se {se[1]:.2f}) n={len(got)}")
    for usual, name in ((True, "usual lineup"), (False, "last lineup")):
        say(f"--- {name}")
        for mmdd in CUTOFFS:
            L = [g for g in later[usual] if g.cutoff == mmdd]
            ice = np.array([g.ice for g in L])
            S = np.array([g.form + g.lineup + g.goalie for g in L])
            y = np.array([g.won for g in L], dtype=float)
            b, se, _ = offset_fit(ice, S[:, None], y)
            parts = np.array([[g.form, g.lineup, g.goalie, g.moved] for g in L])
            bp, sp, _ = offset_fit(ice, parts, y)
            p = 1 / (1 + np.exp(-(ice + S)))
            ll = -np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))
            say(
                f"{mmdd} n={len(L)} log loss {ll:.4f} slope {b[0]:.2f} (se {se[0]:.2f}) | "
                + " ".join(
                    f"{k} {v:.2f} (se {e:.2f})"
                    for k, v, e in zip(("form", "lineup", "goalie", "moved"), bp, sp, strict=True)
                )
                + f" | spread {spread(L):.3f}, at that slope {spread(L, b[0]):.3f}"
            )
    for slope in (0.0, 0.85, 1.0):  # 0 = every team is equally good from here on
        for sd in (0.0, 0.1, 0.2, 0.3) if slope else (0.0,):
            text = []
            pooled = []
            right = held = spots = 0
            for mmdd in CUTOFFS:
                pairs = []
                for season, cut, records, board, final in boards:
                    if cut != mmdd or season in ODD_SEASONS:
                        continue
                    fixtures, s = board[True]
                    mean = sum(s.values()) / len(s)
                    s = {t: mean + slope * (v - mean) for t, v in s.items()}
                    g = groups(season)
                    before = [x for x in games if x.season_id < season]
                    p_ot = sum(x.past_regulation for x in before) / len(before)
                    teams, _, key = simulate(
                        records, fixtures, s, sd, replace(CHANCES, past_regulation=p_ot), RUNS
                    )
                    chance = qualified(teams, key, g).mean(axis=0)
                    now = np.array(
                        [[held_key(records[t], played[(season, cut, t)]) for t in teams]]
                    )
                    end = np.array(
                        [[final[t].points * 1e4 + final[t].reg_wins * 1e2 + final[t].row
                          for t in teams]]
                    )  # fmt: skip
                    made = qualified(teams, end, g)[0]
                    right += int(((chance > 0.5) & made).sum())
                    held += int((qualified(teams, now, g)[0] & made).sum())
                    spots += int(made.sum())
                    pairs += [(float(p), int(m)) for p, m in zip(chance, made, strict=True)]
                pooled += pairs
                clip = [(min(max(p, 0.001), 0.999), m) for p, m in pairs]
                text.append(
                    f"{mmdd} n={len(pairs)} log loss "
                    f"{-np.mean([log(p if m else 1 - p) for p, m in clip]):.4f} "
                    f"Brier {np.mean([(p - m) ** 2 for p, m in pairs]):.4f}"
                )
            say(f"slope {slope} spread {sd}: " + " | ".join(text))
            say(
                f"    of {spots} playoff teams {right} had a chance over 50%, {held} held a spot that day"
            )
            if (slope, sd) != (1.0, SPREAD):
                continue
            for lo, hi in ((0, 0.1), (0.1, 0.3), (0.3, 0.5), (0.5, 0.7), (0.7, 0.9), (0.9, 1.01)):
                got = [(p, m) for p, m in pooled if lo <= p < hi]
                if got:
                    say(
                        f"    {lo:.1f}-{min(hi, 1):.1f}: n={len(got)} chance "
                        f"{np.mean([p for p, _ in got]):.3f} made it {np.mean([m for _, m in got]):.3f}"
                    )
    return lines
