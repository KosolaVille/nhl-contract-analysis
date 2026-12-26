"""Paid off (Ville 2026-12-26): has a player's own play this season been worth his whole
season's pay yet? Pure functions; the /paid-off route feeds them.

What he has earned so far is his value at this season's pace times the share of the season
played, so a missed game adds nothing but his share of the league minimum. The day he passed his cap hit comes from the model
runs. A value also jumps when the model itself is changed, and that is not a day he played,
so a pass gets a date only when the same model saw him below the line and then above it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from math import ceil

from nhl_api.movers import comparable, game_days


def stretches(runs: Sequence[Mapping]) -> dict[int, int]:
    """run_id -> number of the stretch of runs made by the same model. runs: oldest first.
    A run that does not say which model made it stands alone."""
    out: dict[int, int] = {}
    before = None
    n = 0
    for run in runs:
        same = before is not None and "model_version" in run["params"] and comparable(before, run)
        n += not same
        out[run["run_id"]] = n
        before = run
    return out


def last_game_day(run: Mapping) -> date:
    """The newest day of games the run knows."""
    return game_days(run["run_at"]) - timedelta(days=1)


def paid_status(
    turns: Sequence[Mapping],
    earned_now: bool,
    stretch: Mapping[int, int],
    runs: Mapping[int, Mapping],
) -> tuple[bool, date | None]:
    """Is he paid off, and since which day of games (None: not known)?

    turns: his first run and every run where he changed sides of the line, oldest first, as
    {run_id, before (his previous run, None in the first), earned}. A passed line stays passed
    while the same model is in use, even if a poor week takes him back under it."""
    since: date | None = None
    held: int | None = None  # the stretch in which the pass counts even below the line
    for t in turns:
        here = stretch[t["run_id"]]
        by_games = t["before"] is not None and stretch[t["before"]] == here
        if t["earned"]:
            if held != here:
                since = last_game_day(runs[t["run_id"]]) if by_games else None
            held = here
        else:
            # Under the line again: the games may do that, but a changed model starts afresh.
            held = here if by_games else None
    if earned_now or (held is not None and held == max(stretch.values(), default=None)):
        return True, since
    return False, None


def games_to_go(cap_hit: float, value: float, progress: float, season_games: float) -> int | None:
    """Games to play before he passes his cap hit at this pace, for a team level with the league.
    None: the season ends first."""
    if value <= 0 or cap_hit > value:
        return None
    return max(1, ceil((cap_hit / value - progress) * season_games - 1e-9))


def headliners(players: Sequence[Mapping], top: int) -> list[Mapping]:
    """The newest dated passes, then those closest to passing, `top` of each.
    Ties keep the order of `players`, as on the page (paidOff.ts)."""
    dated = [p for p in players if p["paid"] and p["paid_on"]]
    dated.sort(key=lambda p: (-p["paid_on"].toordinal(), -p["cap_hit"]))
    coming = [p for p in players if p["games_to_go"] is not None]
    coming.sort(key=lambda p: (p["games_to_go"], -p["cap_hit"]))
    return dated[:top] + coming[:top]
