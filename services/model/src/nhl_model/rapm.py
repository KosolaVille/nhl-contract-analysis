"""Regularized adjusted plus-minus (RAPM) at 5v5, from shift charts, play-by-play and
MoneyPuck shot xG (Ville 2026-12-10). Pure functions; numpy/scipy for the regression.

Why: on/off numbers compare a player with his own teammates and ignore who he plays with
and against and where his shifts start. Defensive defencemen who start in their own zone
look worse than they are, and the experiments of 2026-12-10 that tried to fix defence with
box-score merits all failed. RAPM estimates every player's own effect on the rates at once.

1. Stints. A game is cut wherever the skaters on the ice change or a faceoff is taken.
   A stint is 5v5 when both teams have five skaters (goalies are left out of the count).
2. Shots. Each MoneyPuck unblocked attempt is put in the stint that holds its time
   (start < time <= end: a shot at the second of a change belongs to the players on the
   ice before it). Only shots MoneyPuck also calls 5v5 count, and none on an empty net.
3. Regression. Each 5v5 stint gives two rows, one per attacking team: the attacking
   team's xG per 60 in the stint, weighted by its length, explained by
   intercept + attacking home + zone start + score state + its five skaters' offence
   + the five defenders' defence. Zone start (O/D/N from the attacking team's view) is
   set only for stints that begin with a faceoff; others are on-the-fly. Score state is
   the attacking team's goal difference at the stint start, clipped to -2..+2.
4. Ridge: player coefficients are pulled to zero (league average) by lambda, chosen by
   five-fold cross-validation over games. Covariates are not penalized.

A player's offence coefficient is his effect on his team's xG for per 60 when he is on
the ice; defence likewise on xG against (negative = suppresses). Times his 5v5 hours they
are goals, the units of ev_offense and ev_defense in GAR.
"""

from __future__ import annotations

import bisect
from array import array
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np
from scipy import sparse

PERIOD_SEC = 1200
LAMBDA_GRID = (300.0, 1_000.0, 3_000.0, 10_000.0, 30_000.0, 100_000.0, 300_000.0)
FOLDS = 5
COVARIATES = ("home", "zone_o", "zone_d", "zone_n", "lead_2", "lead_1", "trail_1", "trail_2")


@dataclass(frozen=True)
class ShiftIn:
    player_id: int
    team_id: int
    period: int
    start_sec: int
    end_sec: int


@dataclass(frozen=True)
class EventIn:
    game_sec: int
    type_key: str  # only 'faceoff' and 'goal' are used
    owner_team_id: int | None
    zone_code: str | None


@dataclass(frozen=True)
class ShotIn:
    game_sec: int
    is_home: bool
    x_goal: float
    home_skaters: int | None
    away_skaters: int | None
    empty_net: bool
    is_goal: bool = False


@dataclass(frozen=True)
class GameIn:
    game_id: int
    home_team_id: int
    away_team_id: int
    shifts: list[ShiftIn]
    events: list[EventIn]
    shots: list[ShotIn]


@dataclass(frozen=True)
class Stint:
    game_id: int
    start: int
    end: int
    home: tuple[int, ...]
    away: tuple[int, ...]
    home_zone: str | None  # O, D, N if the stint began with a faceoff; None = on the fly
    home_diff: int  # home goals minus away goals at the start
    home_xg: float = 0.0
    away_xg: float = 0.0

    @property
    def seconds(self) -> int:
        return self.end - self.start


@dataclass
class GameDiagnostics:
    stints_5v5: int = 0
    seconds_5v5: int = 0
    shots_5v5: int = 0
    shots_unmatched: int = 0  # MoneyPuck 5v5 but our stint is not 5v5, or no stint
    goals: int = 0
    goals_matched: int = 0  # MoneyPuck goal with a play-by-play goal within a second

    def add(self, other: GameDiagnostics) -> None:
        for k in vars(self):
            setattr(self, k, getattr(self, k) + getattr(other, k))


_FLIP = {"O": "D", "D": "O", "N": "N"}


def build_stints(game: GameIn, goalies: set[int]) -> tuple[list[Stint], GameDiagnostics]:
    """All 5v5 stints of one game, with the shots' xG attached."""
    diag = GameDiagnostics()
    faceoffs: dict[int, str] = {}
    for e in game.events:
        if e.type_key == "faceoff":
            zone = e.zone_code or "N"
            home_zone = zone if e.owner_team_id == game.home_team_id else _FLIP.get(zone, "N")
            faceoffs.setdefault(e.game_sec, home_zone)
    goal_times = sorted(
        (e.game_sec, e.owner_team_id == game.home_team_id)
        for e in game.events
        if e.type_key == "goal"
    )

    stints: list[Stint] = []
    by_period: dict[int, list[ShiftIn]] = {}
    for s in game.shifts:
        if s.player_id not in goalies:
            by_period.setdefault(s.period, []).append(s)
    for period, shifts in sorted(by_period.items()):
        p0, p1 = (period - 1) * PERIOD_SEC, period * PERIOD_SEC
        cuts = {s.start_sec for s in shifts} | {s.end_sec for s in shifts}
        cuts |= {t for t in faceoffs if p0 <= t < p1}
        times = sorted(cuts)
        starts: dict[int, list[ShiftIn]] = {}
        ends: dict[int, list[ShiftIn]] = {}
        for s in shifts:
            starts.setdefault(s.start_sec, []).append(s)
            ends.setdefault(s.end_sec, []).append(s)
        # open shifts per player: the feed can hold overlapping shifts for one player
        on: dict[int, int] = {}
        team_of: dict[int, int] = {}
        for a, b in zip(times, times[1:], strict=False):
            for s in ends.get(a, []):
                on[s.player_id] -= 1
            for s in starts.get(a, []):
                on[s.player_id] = on.get(s.player_id, 0) + 1
                team_of[s.player_id] = s.team_id
            here = [p for p, n in on.items() if n > 0]
            home = tuple(sorted(p for p in here if team_of[p] == game.home_team_id))
            away = tuple(sorted(p for p in here if team_of[p] == game.away_team_id))
            if len(home) != 5 or len(away) != 5:
                continue
            diff = 0
            for t, is_home in goal_times:
                if t > a:
                    break
                diff += 1 if is_home else -1
            stints.append(Stint(game.game_id, a, b, home, away, faceoffs.get(a), diff))

    # attach shots: the stint with start < time <= end
    begins = [s.start for s in stints]
    xg = [[0.0, 0.0] for _ in stints]
    pbp_goals = [t for t, _ in goal_times]
    for shot in game.shots:
        if shot.is_goal:
            diag.goals += 1
            i = bisect.bisect_left(pbp_goals, shot.game_sec - 1)
            if i < len(pbp_goals) and pbp_goals[i] <= shot.game_sec + 1:
                diag.goals_matched += 1
        if shot.empty_net or shot.home_skaters != 5 or shot.away_skaters != 5:
            continue
        i = bisect.bisect_left(begins, shot.game_sec) - 1
        if i < 0 or not (stints[i].start < shot.game_sec <= stints[i].end):
            diag.shots_unmatched += 1
            continue
        xg[i][0 if shot.is_home else 1] += shot.x_goal
        diag.shots_5v5 += 1
    out = []
    for s, (h, a) in zip(stints, xg, strict=True):
        out.append(Stint(s.game_id, s.start, s.end, s.home, s.away, s.home_zone, s.home_diff, h, a))
    diag.stints_5v5 = len(out)
    diag.seconds_5v5 = sum(s.seconds for s in out)
    return out, diag


# ---------------------------------------------------------------- regression
@dataclass(frozen=True)
class Design:
    X: sparse.csr_matrix
    y: np.ndarray  # xG per 60
    w: np.ndarray  # seconds
    group: np.ndarray  # fold of each row (by game)
    players: list[int]
    toi_sec: dict[int, int]

    @property
    def n_cov(self) -> int:
        return 1 + len(COVARIATES)  # intercept first


def _cov_row(home: bool, zone: str | None, diff: int) -> list[float]:
    d = max(-2, min(2, diff))
    return [
        1.0 if home else 0.0,
        1.0 if zone == "O" else 0.0,
        1.0 if zone == "D" else 0.0,
        1.0 if zone == "N" else 0.0,
        1.0 if d == 2 else 0.0,
        1.0 if d == 1 else 0.0,
        1.0 if d == -1 else 0.0,
        1.0 if d == -2 else 0.0,
    ]


def design(stints: Iterable[Stint]) -> Design:
    """Two rows per stint; columns: intercept, covariates, offence per player,
    defence per player."""
    stints = [s for s in stints if s.seconds > 0]
    players = sorted({p for s in stints for p in s.home + s.away})
    col = {p: i for i, p in enumerate(players)}
    k = 1 + len(COVARIATES)
    n_p = len(players)
    # compact arrays: a season is ~800k rows x ~21 entries
    rows, cols = array("i"), array("i")
    y, w, grp = array("d"), array("d"), array("b")
    toi: dict[int, int] = {}
    r = 0
    for s in stints:
        for p in s.home + s.away:
            toi[p] = toi.get(p, 0) + s.seconds
        fold = s.game_id % FOLDS
        for home_att in (True, False):
            att, dfn = (s.home, s.away) if home_att else (s.away, s.home)
            zone = s.home_zone if home_att else (_FLIP[s.home_zone] if s.home_zone else None)
            diff = s.home_diff if home_att else -s.home_diff
            cov = [1.0, *_cov_row(home_att, zone, diff)]  # all entries are 0 or 1
            idx = [j for j, v in enumerate(cov) if v]
            idx += [k + col[p] for p in att]
            idx += [k + n_p + col[p] for p in dfn]
            rows.extend([r] * len(idx))
            cols.extend(idx)
            xg = s.home_xg if home_att else s.away_xg
            y.append(xg * 3600.0 / s.seconds)
            w.append(float(s.seconds))
            grp.append(fold)
            r += 1
    ri, ci = np.frombuffer(rows, dtype=np.int32), np.frombuffer(cols, dtype=np.int32)
    X = sparse.csr_matrix((np.ones(len(ri)), (ri, ci)), shape=(r, k + 2 * n_p))
    return Design(X, np.array(y), np.array(w), np.array(grp, dtype=np.int64), players, toi)


def _penalty(d: Design, lam: float) -> np.ndarray:
    pen = np.full(d.X.shape[1], lam)
    pen[: d.n_cov] = 1e-6  # covariates and intercept: effectively free
    return pen


def _gram(d: Design, mask: np.ndarray) -> tuple[np.ndarray, np.ndarray, float]:
    Xm = d.X[mask]
    wm = d.w[mask]
    ym = d.y[mask]
    XtW = Xm.T.multiply(wm).tocsr()
    G = (XtW @ Xm).toarray()
    b = XtW @ ym
    return G, np.asarray(b).ravel(), float(np.sum(wm * ym * ym))


def choose_lambda(d: Design, grid: Iterable[float] = LAMBDA_GRID) -> tuple[float, dict]:
    """Five-fold cross-validation over games: the lambda with the least weighted
    squared error on held-out games."""
    parts = [_gram(d, d.group == f) for f in range(FOLDS)]
    G_all = sum(p[0] for p in parts)
    b_all = sum(p[1] for p in parts)
    errors = {}
    for lam in grid:
        pen = np.diag(_penalty(d, lam))
        sse = 0.0
        for G_k, b_k, yy_k in parts:
            beta = np.linalg.solve(G_all - G_k + pen, b_all - b_k)
            sse += yy_k - 2 * beta @ b_k + beta @ G_k @ beta
        errors[lam] = sse / float(d.w.sum())
    best = min(errors, key=errors.get)
    return best, errors


@dataclass(frozen=True)
class RapmFit:
    lam: float
    intercept: float
    covariates: dict[str, float]
    xgf60: dict[int, float]  # offence: + = more xG for
    xga60: dict[int, float]  # defence: + = more xG against (worse)
    toi_sec: dict[int, int]
    cv_error: dict[float, float]


def fit(d: Design, lam: float | None = None) -> RapmFit:
    errors: dict[float, float] = {}
    if lam is None:
        lam, errors = choose_lambda(d)
    G, b, _ = _gram(d, np.ones(len(d.y), dtype=bool))
    beta = np.linalg.solve(G + np.diag(_penalty(d, lam)), b)
    k, n_p = d.n_cov, len(d.players)
    return RapmFit(
        lam=lam,
        intercept=float(beta[0]),
        covariates={c: float(beta[1 + i]) for i, c in enumerate(COVARIATES)},
        xgf60={p: float(beta[k + i]) for i, p in enumerate(d.players)},
        xga60={p: float(beta[k + n_p + i]) for i, p in enumerate(d.players)},
        toi_sec=d.toi_sec,
        cv_error=errors,
    )
