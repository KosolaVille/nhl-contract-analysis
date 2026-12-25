"""A defenceman's job: the minutes his coach trusts him with. Pure functions.

GAR misses most of a defenceman's defending. Its on/off part barely registers it, and it
takes off goals for shooting and passing less than the average defenceman. Priced on GAR
alone, a first-pair shutdown defenceman was worth the minimum (Slavin). The value of a
defenceman's contract therefore prices his GAR and his job (2026-12-25, the same
idea as Deserved in skater_next.py):

- ev  hours at even strength beyond FRINGE_EV_MIN a game, about what a third pair gets
- sh  hours short-handed

Hours are season totals, like GAR: a player who misses half of the season does half of the
job. Forwards are priced on GAR alone; it sees them better.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from nhl_model.backtest import MIN_TOI_SEC, TARGET_SEASONS, GarBySeason
from nhl_model.features import SEASON_WEIGHTS, previous_seasons

if TYPE_CHECKING:  # skater_next reads valuation, which reads this module
    from nhl_model.skater_next import Line

FRINGE_EV_MIN = 14.0  # as in skater_next._job


@dataclass(frozen=True)
class Role:
    ev: float = 0.0  # hours a season beyond a fringe defenceman's even-strength time
    sh: float = 0.0  # hours a season short-handed

    def times(self, x: float) -> Role:
        return Role(self.ev * x, self.sh * x)

    def plus(self, other: Role) -> Role:
        return Role(self.ev + other.ev, self.sh + other.sh)


def role_of(games: int, ev_toi_sec: float, sh_toi_sec: float) -> Role:
    extra_min = max(ev_toi_sec / 60 - FRINGE_EV_MIN * games, 0.0)
    return Role(extra_min / 60, sh_toi_sec / 3600)


def jobs_of(box: Mapping[tuple[int, int], Line]) -> dict[int, dict[int, Role]]:
    """Player -> season -> job, from the box score (SkaterFacts.box). Every skater is in it;
    the callers use the defencemen."""
    out: dict[int, dict[int, Role]] = defaultdict(dict)
    for (pid, sid), b in box.items():
        out[pid][sid] = role_of(b.games, b.ev_toi, b.sh_toi)
    return dict(out)


def project_role(
    seasons: Mapping[int, Role], target: int, now: Role | None = None, progress: float = 0.0
) -> Role:
    """Expected job in the target season, weighted like the expected ice time in
    valuation.project: plain season weights, this season's pace by the share of it played."""
    used = [
        (w, seasons[sid])
        for w, sid in zip(SEASON_WEIGHTS, previous_seasons(target), strict=True)
        if sid in seasons
    ]
    past = Role()
    for w, r in used:
        past = past.plus(r.times(w / sum(w for w, _ in used)))
    a = min(max(progress, 0.0), 1.0)
    if now is None or a == 0.0:
        return past
    pace = now.times(1 / a)
    return pace if not used else past.times(1 - a).plus(pace.times(a))


def job_error(
    gar: GarBySeason,
    jobs: Mapping[int, Mapping[int, Role]],
    worth: Callable[[Role], float],
    targets: list[int] | None = None,
) -> float:
    """Ice-time-weighted RMSE of worth(expected job) against the job he got, over the
    backtest seasons: the same players and weights as backtest.projection_rmse."""
    num = den = 0.0
    for target in targets or TARGET_SEASONS:
        for r in gar.get(target, []):
            his = jobs.get(r.player_id, {})
            if r.position_group != "D" or r.toi_all_sec < MIN_TOI_SEC or target not in his:
                continue
            if not any(sid in his for sid in previous_seasons(target)):
                continue
            num += (worth(project_role(his, target)) - worth(his[target])) ** 2 * r.toi_all_sec
            den += r.toi_all_sec
    return (num / den) ** 0.5 if den else 0.0
