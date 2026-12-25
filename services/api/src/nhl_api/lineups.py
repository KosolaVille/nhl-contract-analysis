"""Lines from shift charts, and the best lineup if everyone were healthy (Ville 2026-12-25).
Pure functions; the /teams/{abbrev}/lineup route feeds them.

Who plays with whom is the time skaters shared at five-on-five: the forwards are split into
threes and the defencemen into pairs so that the shared time is as large as it can be. When
the NHL has no shift chart of the game (about 4 in 10 in 2026-27), the shared time of the
team's earlier games is used, the newest counting most. Checked on 2026-27 games that do
have a chart: 57 % of the lines and 78 % of the pairs come out exactly right that way.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from itertools import combinations
from statistics import median

FORWARDS, DEFENCE = 12, 6
CENTRES = 4
CENTRE_DRAWS = 5.0  # faceoffs a game: takes them regularly
OLDER_GAME = 0.6  # weight of each game further back

Pair = tuple[int, int]


@dataclass(frozen=True)
class Skater:
    player_id: int
    position: str  # C, L, R or D
    shoots: str | None = None
    draws: float | None = None  # faceoffs taken a game, None = not known
    rank: float = 0.0  # what the order goes by: value, or ice time in a played game


def pair(a: int, b: int) -> Pair:
    return (a, b) if a < b else (b, a)


# ------------------------------------------------------------------ who played together
def shared_time(
    shifts: Iterable[tuple[int, int, int, int]], goalies: set[int]
) -> dict[Pair, float]:
    """Seconds each two teammates shared at five-on-five, both goalies in.
    shifts: (player_id, team_id, start_sec, end_sec) of one game, both teams."""
    on: dict[int, list] = defaultdict(list)
    off: dict[int, list] = defaultdict(list)
    for player, team, start, end in shifts:
        on[start].append((team, player))
        off[end].append((team, player))
    ice: dict[int, set[int]] = defaultdict(set)
    out: Counter[Pair] = Counter()
    before = 0
    for t in sorted(on.keys() | off.keys()):
        if len(ice) == 2 and all(len(s - goalies) == 5 and len(s) == 6 for s in ice.values()):
            for s in ice.values():
                for p in combinations(sorted(s - goalies), 2):
                    out[p] += t - before
        for team, player in off[t]:
            ice[team].discard(player)
        for team, player in on[t]:
            ice[team].add(player)
        before = t
    return dict(out)


def recent_time(games: Sequence[Mapping[Pair, float]]) -> dict[Pair, float]:
    """Shared time of several games, newest first."""
    out: Counter[Pair] = Counter()
    for i, g in enumerate(games):
        for p, sec in g.items():
            out[p] += sec * OLDER_GAME**i
    return dict(out)


def split(ids: Sequence[int], size: int, together: Mapping[Pair, float]) -> list[list[int]]:
    """Split the players into groups of `size` with the most shared time in all. When the
    number does not divide, one group is smaller (11 forwards: three lines and a pair)."""
    n, rest = len(ids), len(ids) % size
    full = (1 << n) - 1

    @cache
    def best(used: int) -> tuple[float, tuple[tuple[int, ...], ...]]:
        if used == full:
            return 0.0, ()
        free = [i for i in range(n) if not used >> i & 1]
        sizes = [size] if len(free) >= size else []
        if rest and len(free) % size == rest:
            sizes.append(rest)
        options = []
        for k in sizes:
            for others in combinations(free[1:], k - 1):
                group = (free[0], *others)
                score, groups = best(used | sum(1 << i for i in group))
                score += sum(together.get(pair(ids[a], ids[b]), 0.0) for a, b in combinations(group, 2))  # fmt: skip
                options.append((score, (group, *groups)))
        return max(options, key=lambda o: o[0])

    return [[ids[i] for i in g] for g in best(0)[1]]


# ------------------------------------------------------------------ places on the ice
def _centre_key(s: Skater) -> tuple:
    """Most faceoffs first; without faceoff data, the listed centres first."""
    draws = s.draws if s.draws is not None else (CENTRE_DRAWS if s.position == "C" else 0.0)
    return (draws, s.position == "C", s.rank)


def takes_draws(s: Skater) -> bool:
    return _centre_key(s)[0] >= CENTRE_DRAWS


def _sides(players: Sequence[Skater], n_left: int) -> tuple[list, list]:
    """Split into left and right, n_left on the left, moving the lowest ranked across.
    Forwards go by the listed wing, others by the hand they shoot with."""

    def is_left(s: Skater) -> bool:
        return (s.position if s.position in "LR" else s.shoots or "L") == "L"

    ordered = sorted(players, key=lambda s: -s.rank)
    lefts = [s for s in ordered if is_left(s)]
    rights = [s for s in ordered if not is_left(s)]
    n_right = len(ordered) - n_left
    while len(lefts) > n_left:
        rights.append(lefts.pop())
    while len(rights) > n_right:
        lefts.append(rights.pop())
    return (
        sorted(lefts, key=lambda s: -s.rank),
        sorted(rights, key=lambda s: -s.rank),
    )


def seat_line(line: Sequence[Skater]) -> list[tuple[str, int]]:
    """[(LW|C|RW, player_id)] of one line, left to right. The centre is whoever takes the
    most faceoffs; two forwards left over get a centre and a wing."""
    centre = max(line, key=_centre_key)
    wings = [s for s in line if s is not centre]
    if len(wings) == 2:
        (lw,), (rw,) = _sides(wings, 1)
        return [("LW", lw.player_id), ("C", centre.player_id), ("RW", rw.player_id)]
    if len(wings) == 1:
        left, _ = _sides(wings, 1)
        return [("LW", left[0].player_id), ("C", centre.player_id)]
    return [("C", centre.player_id)]


def seat_pair(two: Sequence[Skater]) -> list[tuple[str, int]]:
    if len(two) == 1:
        return [("RD" if two[0].shoots == "R" else "LD", two[0].player_id)]
    (ld,), (rd,) = _sides(two, 1)
    return [("LD", ld.player_id), ("RD", rd.player_id)]


def played_lines(
    skaters: Sequence[Skater], together: Mapping[Pair, float]
) -> tuple[list[list[tuple[str, int]]], list[list[tuple[str, int]]]]:
    """(forward lines, defence pairs) of a played game, most used first. Rank = ice time."""
    # In order of ice time, so players without shared time are grouped with their equals.
    skaters = sorted(skaters, key=lambda s: -s.rank)
    by_id = {s.player_id: s for s in skaters}

    def groups(ids: list[int], size: int) -> list[list[Skater]]:
        got = [[by_id[i] for i in g] for g in split(ids, size, together)]
        # Leftover players last, then by average ice time.
        return sorted(got, key=lambda g: (len(g) < size, -sum(s.rank for s in g) / len(g)))

    forwards = [s.player_id for s in skaters if s.position != "D"]
    defence = [s.player_id for s in skaters if s.position == "D"]
    return (
        [seat_line(g) for g in groups(forwards, 3)],
        [seat_pair(g) for g in groups(defence, 2)],
    )


def best_lines(
    skaters: Sequence[Skater],
) -> tuple[list[list[tuple[str, int]]], list[list[tuple[str, int]]]]:
    """The highest ranked twelve forwards and six defencemen, with at least four who take
    faceoffs if the team has them, the best on the first line."""
    ordered = sorted(skaters, key=lambda s: -s.rank)
    forwards = [s for s in ordered if s.position != "D"]
    picked = forwards[:FORWARDS]
    spare = [s for s in forwards[FORWARDS:] if takes_draws(s)]
    while spare and sum(takes_draws(s) for s in picked) < CENTRES:
        out = next((s for s in reversed(picked) if not takes_draws(s)), None)
        if out is None:
            break
        picked[picked.index(out)] = spare.pop(0)
    n_lines = min(CENTRES, (len(picked) + 2) // 3)
    centres = sorted(sorted(picked, key=_centre_key)[-n_lines:] if n_lines else [], key=lambda s: -s.rank)  # fmt: skip
    wings = [s for s in picked if s not in centres]
    left, right = _sides(wings, (len(wings) + 1) // 2)
    lines = []
    for i, c in enumerate(centres):
        line = [("LW", left[i].player_id)] if i < len(left) else []
        line.append(("C", c.player_id))
        line += [("RW", right[i].player_id)] if i < len(right) else []
        lines.append(line)
    defence = [s for s in ordered if s.position == "D"][:DEFENCE]
    ld, rd = _sides(defence, (len(defence) + 1) // 2)
    pairs = [
        [("LD", d.player_id)] + ([("RD", rd[i].player_id)] if i < len(rd) else [])
        for i, d in enumerate(ld)
    ]
    return lines, pairs


# ------------------------------------------------------------ players without a contract on file
# The model values contracts, so a player whose terms are not public has no value, however good
# he is (Celebrini, Schaefer). He gets an estimate: goals above replacement (GAR) per hour this
# season and, counting less, last season, pulled toward zero, over a full season of his usual
# ice time, and then the value of the players the model projects at about the same GAR.
# Tried on the 646 valued skaters of 2026-27: 1.5 M$ off on average, no lean worth noting.
LAST_SEASON_WEIGHT = 0.6
GAR_PRIOR_SEC = 30_000.0  # ice time worth of replacement-level play
SEASON_GAMES = 82
NEIGHBOURS = 5


def estimated_gar(
    this: tuple[float, float] | None, last: tuple[float, float] | None, toi_per_game: float
) -> float | None:
    """this, last: (GAR, ice time in seconds) of the season, None if he did not play."""
    seasons = [(w, s) for w, s in ((1.0, this), (LAST_SEASON_WEIGHT, last)) if s]
    if not seasons or not toi_per_game:
        return None
    gar = sum(w * g for w, (g, _) in seasons)
    toi = sum(w * t for w, (_, t) in seasons)
    return gar / (toi + GAR_PRIOR_SEC) * toi_per_game * SEASON_GAMES


def value_at(gar: float, valued: Sequence[tuple[float, float]]) -> float | None:
    """Median value of the players closest in projected GAR. valued: (GAR, value)."""
    nearest = sorted(valued, key=lambda v: abs(v[0] - gar))[:NEIGHBOURS]
    return median(v for _, v in nearest) if nearest else None
