"""Goals Above Replacement (GAR) for skaters, from MoneyPuck season rows. Pure functions.

A player's season is split into components, each measured in goals:

- ev_offense   5v5 on-ice xG for per 60 minus the team's rate without him, times his 5v5 time,
               shared among the skaters on the ice (divided by 5; 4 on the penalty kill)
- ev_defense   the same for xG against (fewer against = positive)
- finishing    goals minus expected goals on his own shots (all situations)
- powerplay    5v4 on-ice xG for per 60 versus the team's 5v4 rate without him
- penalty_kill 4v5 on-ice xG against per 60 versus the team's 4v5 rate without him
- penalties    (penalties drawn - penalties taken) * goals per power play
- puck         (takeaways - giveaways) per 60 above the position average, times his time,
               times goals per puck event (scorers log far more giveaways than takeaways,
               so the raw difference would punish puck carriers)

The on/off components compare a player with his own teammates, so they average about zero.
Replacement level is the per-60 total of the players outside each team's top 12 forwards
and top 6 defencemen by 5v5 time: the players any team can find at the league minimum
salary. GAR is the total minus what a replacement player would produce in the same time.

Team time without the player is estimated from the team's skater rows: the sum of all
skater ice time in a situation divided by the number of skaters on the ice for that team
(5 at 5v5 and 5v4, 4 at 4v5). A traded player's row carries his last team only; his
off-ice baseline is that team's, which is an accepted approximation.

The two per-event values are starting points. The backtest (nhl_model.backtest) is where
they are checked, and a change to them is a model change to approve like any other.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field, replace

COMPONENTS = (
    "ev_offense",
    "ev_defense",
    "finishing",
    "powerplay",
    "penalty_kill",
    "penalties",
    "puck",
    # Defence merits (Q24); zero unless switched on in Params, kept as candidates until
    # the backtest and Ville accept them.
    "hd_defense",
    "blocks",
    "usage",
    # Individual offence (2026-12-10, Ville's eye-test list): zero unless switched on in
    # Params, candidates until the impact backtest and Ville accept them.
    "shooting",
    "playmaking",
)

SKATERS_ON_ICE = {"5on5": 5, "5on4": 5, "4on5": 4}
TOP_FORWARDS, TOP_DEFENCE = 12, 6


@dataclass(frozen=True)
class Params:
    # A two-minute minor is worth about this many goals to the team on the power play.
    goals_per_penalty: float = 0.17
    # Value of one takeaway minus giveaway; small on purpose until the backtest says otherwise.
    goals_per_puck_event: float = 0.01
    # Candidates (0 = off):
    # extra weight on high-danger xG against at 5v5 (0.5 = high-danger chances count 1.5x)
    hd_extra: float = 0.0
    # goals per blocked shot above the position average for his ice time
    goals_per_block: float = 0.0
    # goals per net defensive-zone start (d-zone minus o-zone starts) above the position
    # average: credit for hard minutes
    goals_per_dz_start: float = 0.0
    # Individual offence: credit per expected goal of his own shots, and per primary
    # assist, above the position average for his ice time. On-ice xG already holds a fifth
    # of these, so the credit is for the part the even split leaves out. On by default
    # since 2026-12-10 (Ville: "tehdään ehdotetut korjaukset"); backtest-impact grids them.
    # 0.8: the only weight that passed backtest-impact (7/8 seasons, 2026-12-10).
    credit_per_ixg: float = 0.8
    goals_per_primary_assist: float = 0.5
    # Candidate Q1 (Ville 2026-12-10): a defenceman's shooting and playmaking only add.
    # Defensive defencemen lost 3-9 GAR for shooting and passing below the D average with
    # nothing to offset it, since the defensive side barely registers. The replacement pool
    # is floored too, so the D replacement level rises and part of the lift goes. Off until
    # backtest-impact (D) and eval accept it.
    d_offence_floor: bool = False
    # Candidate rapm_ev (Ville 2026-12-10, RAPM data): ev_offense and ev_defense from the
    # player's 5v5 RAPM (nhl_model.rapm) times his 5v5 hours instead of his on/off share.
    # Players without a RAPM row keep on/off. Off until backtest-impact and eval accept it.
    rapm_ev: bool = False

    @property
    def defence_merits(self) -> bool:
        return bool(self.hd_extra or self.goals_per_block or self.goals_per_dz_start)

    @property
    def individual_offence(self) -> bool:
        return bool(self.credit_per_ixg or self.goals_per_primary_assist)


@dataclass(frozen=True)
class SituationRow:
    toi_sec: float
    on_xgf: float
    on_xga: float
    on_hd_xga: float = 0.0  # high-danger part of on_xga


@dataclass(frozen=True)
class SkaterSeason:
    player_id: int
    season_id: int
    team: str
    position_group: str  # F or D
    toi_all_sec: float
    situations: dict[str, SituationRow]  # 5on5, 5on4, 4on5
    goals: float = 0.0
    xgoals: float = 0.0
    penalties_drawn: float = 0.0
    penalties_taken: float = 0.0
    takeaways: float = 0.0
    giveaways: float = 0.0
    blocks: float = 0.0
    dz_starts: float = 0.0
    oz_starts: float = 0.0
    primary_assists: float = 0.0
    # Actual goals for and against while he was on the ice, all situations (impact target).
    on_gf: float = 0.0
    on_ga: float = 0.0
    # 5v5 RAPM (xG per 60 effects; xga60 + = more against), if fitted for the season.
    rapm_xgf60: float | None = None
    rapm_xga60: float | None = None


@dataclass(frozen=True)
class GarRow:
    player_id: int
    season_id: int
    team: str
    position_group: str
    toi_all_sec: float
    components: dict[str, float]
    total: float
    replacement: float
    gar: float = field(default=0.0)

    @property
    def gar_per_60(self) -> float:
        return self.gar / self.toi_all_sec * 3600 if self.toi_all_sec else 0.0


@dataclass(frozen=True)
class _TeamTotals:
    toi: float
    xgf: float
    xga: float
    hd_xga: float = 0.0


def _team_totals(rows: list[SkaterSeason]) -> dict[tuple[str, str], _TeamTotals]:
    acc: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
    for r in rows:
        for sit, s in r.situations.items():
            a = acc[(r.team, sit)]
            a[0] += s.toi_sec
            a[1] += s.on_xgf
            a[2] += s.on_xga
            a[3] += s.on_hd_xga
    out = {}
    for (team, sit), (toi, xgf, xga, hd) in acc.items():
        n = SKATERS_ON_ICE[sit]
        # Every on-ice event is counted once per skater on the ice.
        out[(team, sit)] = _TeamTotals(toi / n, xgf / n, xga / n, hd / n)
    return out


def _on_off(s: SituationRow, team: _TeamTotals) -> tuple[float, float]:
    """(xGF effect, xGA effect) in goals: on-ice rate minus off-ice rate, times on-ice time."""
    off_toi = team.toi - s.toi_sec
    if s.toi_sec <= 0 or off_toi <= 0:
        return 0.0, 0.0
    hours = s.toi_sec / 3600
    on_f, on_a = s.on_xgf / hours, s.on_xga / hours
    off_f = (team.xgf - s.on_xgf) / (off_toi / 3600)
    off_a = (team.xga - s.on_xga) / (off_toi / 3600)
    return (on_f - off_f) * hours, (off_a - on_a) * hours


def position_rates(rows: list[SkaterSeason], stat) -> dict[str, float]:
    """Average of stat(row) per 60 by position group."""
    out = {}
    for pos in ("F", "D"):
        group = [r for r in rows if r.position_group == pos]
        toi = sum(r.toi_all_sec for r in group)
        out[pos] = sum(stat(r) for r in group) / toi * 3600 if toi else 0.0
    return out


def _puck(r: SkaterSeason) -> float:
    return r.takeaways - r.giveaways


def _net_dz(r: SkaterSeason) -> float:
    return r.dz_starts - r.oz_starts


def puck_rates(rows: list[SkaterSeason]) -> dict[str, float]:
    """Average (takeaways - giveaways) per 60 by position group."""
    return position_rates(rows, _puck)


def components(
    r: SkaterSeason,
    teams: dict,
    params: Params,
    puck_avg: dict[str, float] | None = None,
    averages: dict[str, dict[str, float]] | None = None,
) -> dict[str, float]:
    def effect(sit: str) -> tuple[float, float]:
        # The on-ice difference belongs to everyone on the ice; this player's share of it.
        s, t = r.situations.get(sit), teams.get((r.team, sit))
        if not (s and t):
            return 0.0, 0.0
        f, a = _on_off(s, t)
        return f / SKATERS_ON_ICE[sit], a / SKATERS_ON_ICE[sit]

    ev_f, ev_a = effect("5on5")
    use_rapm = params.rapm_ev and r.rapm_xgf60 is not None and r.rapm_xga60 is not None
    if use_rapm:
        h5 = r.situations["5on5"].toi_sec / 3600 if "5on5" in r.situations else 0.0
        ev_f, ev_a = r.rapm_xgf60 * h5, -r.rapm_xga60 * h5
    hd = 0.0
    s5, t5 = r.situations.get("5on5"), teams.get((r.team, "5on5"))
    if params.hd_extra and s5 and t5 and not use_rapm:  # RAPM already holds the defence
        _, hd_a = _on_off(
            SituationRow(s5.toi_sec, 0.0, s5.on_hd_xga), _TeamTotals(t5.toi, 0.0, t5.hd_xga)
        )
        hd = params.hd_extra * hd_a / SKATERS_ON_ICE["5on5"]
    avg = averages or {}
    hours = r.toi_all_sec / 3600

    def above_average(name: str, value: float) -> float:
        return value - avg.get(name, {}).get(r.position_group, 0.0) * hours

    def floor(goals: float) -> float:
        return max(goals, 0.0) if params.d_offence_floor and r.position_group == "D" else goals

    pp_f, _ = effect("5on4")
    _, pk_a = effect("4on5")
    return {
        "ev_offense": ev_f,
        "ev_defense": ev_a,
        "finishing": r.goals - r.xgoals,
        "powerplay": pp_f,
        "penalty_kill": pk_a,
        "penalties": (r.penalties_drawn - r.penalties_taken) * params.goals_per_penalty,
        "puck": (
            r.takeaways
            - r.giveaways
            - (puck_avg or {}).get(r.position_group, 0.0) * r.toi_all_sec / 3600
        )
        * params.goals_per_puck_event,
        "hd_defense": hd,
        "blocks": above_average("blocks", r.blocks) * params.goals_per_block,
        "usage": above_average("net_dz", _net_dz(r)) * params.goals_per_dz_start,
        "shooting": floor(above_average("ixg", r.xgoals) * params.credit_per_ixg),
        "playmaking": floor(
            above_average("a1", r.primary_assists) * params.goals_per_primary_assist
        ),
    }


def with_rapm(rows: list[SkaterSeason], rapm: dict[int, tuple[float, float]]) -> list[SkaterSeason]:
    """The same season with each player's 5v5 RAPM (xgf60, xga60) attached."""
    return [
        replace(r, rapm_xgf60=rapm[r.player_id][0], rapm_xga60=rapm[r.player_id][1])
        if r.player_id in rapm
        else r
        for r in rows
    ]


def replacement_pool(rows: list[SkaterSeason]) -> set[int]:
    """Players outside their team's top 12 F / top 6 D by 5v5 time."""
    by_team: dict[tuple[str, str], list[SkaterSeason]] = defaultdict(list)
    for r in rows:
        by_team[(r.team, r.position_group)].append(r)
    pool = set()
    for (_, pos), group in by_team.items():
        keep = TOP_DEFENCE if pos == "D" else TOP_FORWARDS
        group.sort(key=lambda r: r.situations.get("5on5", SituationRow(0, 0, 0)).toi_sec)
        pool.update(r.player_id for r in group[: max(len(group) - keep, 0)])
    return pool


def season_gar(rows: list[SkaterSeason], params: Params | None = None) -> list[GarRow]:
    """GAR for every skater in one season (all rows must share season_id)."""
    params = params or Params()
    teams = _team_totals(rows)
    puck_avg = puck_rates(rows)
    averages = {
        "blocks": position_rates(rows, lambda r: r.blocks),
        "net_dz": position_rates(rows, _net_dz),
        "ixg": position_rates(rows, lambda r: r.xgoals),
        "a1": position_rates(rows, lambda r: r.primary_assists),
    }
    comps = {r.player_id: components(r, teams, params, puck_avg, averages) for r in rows}
    pool = replacement_pool(rows)
    rate: dict[str, float] = {}
    for pos in ("F", "D"):
        members = [r for r in rows if r.player_id in pool and r.position_group == pos]
        toi = sum(r.toi_all_sec for r in members)
        goals = sum(sum(comps[r.player_id].values()) for r in members)
        rate[pos] = goals / toi * 3600 if toi else 0.0
    out = []
    for r in rows:
        c = {k: round(v, 4) for k, v in comps[r.player_id].items()}
        total = sum(comps[r.player_id].values())
        repl = rate.get(r.position_group, 0.0) * r.toi_all_sec / 3600
        out.append(
            GarRow(
                player_id=r.player_id,
                season_id=r.season_id,
                team=r.team,
                position_group=r.position_group,
                toi_all_sec=r.toi_all_sec,
                components=c,
                total=round(total, 4),
                replacement=round(repl, 4),
                gar=round(total - repl, 4),
            )
        )
    return out


def replacement_rates(rows: list[GarRow]) -> dict[str, float]:
    """Replacement level per 60 by position group, ice-time weighted over the given rows."""
    out = {}
    for pos in ("F", "D"):
        group = [r for r in rows if r.position_group == pos]
        toi = sum(r.toi_all_sec for r in group)
        out[pos] = sum(r.replacement for r in group) / toi * 3600 if toi else 0.0
    return out


def with_replacement_rates(rows: list[GarRow], rates: dict[str, float]) -> list[GarRow]:
    """The same rows with replacement (and GAR) set from fixed per-60 rates.

    A season under way is a poor sample for the replacement level: its pool (players
    outside the top 12 F / 6 D by ice time) is thin and mixes in injured regulars, and in
    2026-27 it put the defence level at a third of the usual. The value then uses the
    level of the complete seasons before it."""
    out = []
    for r in rows:
        if r.position_group not in rates:
            out.append(r)
            continue
        repl = rates[r.position_group] * r.toi_all_sec / 3600
        out.append(replace(r, replacement=round(repl, 4), gar=round(r.total - repl, 4)))
    return out


# ------------------------------------------------------------------ role-based replacement
# Candidate "role_replacement" (Q6, Ville 2026-12-10). A player off the waiver wire can
# fill a depth role, not a top one: ice time beyond what a team's depth regulars play
# (forwards ranked 7-12, defencemen 5-6 by all-situations ice time; GAR rows keep no
# 5v5 time, so the ranks are close to, not exactly, the complement of the fringe pool)
# has to come from a regular. Those
# extra hours are measured against the depth regulars' rate instead of the fringe pool's,
# so heavy minutes alone no longer earn the full replacement credit.
DEPTH_RANKS = {"F": (6, 12), "D": (4, 6)}  # (first rank excluded, last rank included)


@dataclass(frozen=True)
class RoleLevel:
    fringe: float  # per 60, the usual replacement rate
    depth: float  # per 60, the depth regulars' total
    depth_hours: float  # median season hours of a depth regular


def role_levels(rows: list[GarRow]) -> dict[str, RoleLevel]:
    """Per position: fringe and depth-regular rates and the depth regulars' median hours,
    from one or more complete seasons of GAR rows."""
    by_team: dict[tuple[int, str, str], list[GarRow]] = defaultdict(list)
    for r in rows:
        by_team[(r.season_id, r.team, r.position_group)].append(r)
    depth: dict[str, list[GarRow]] = defaultdict(list)
    for (_, _, pos), group in by_team.items():
        if pos not in DEPTH_RANKS:
            continue
        lo, hi = DEPTH_RANKS[pos]
        group.sort(key=lambda r: r.toi_all_sec, reverse=True)
        depth[pos].extend(group[lo:hi])
    fringe = replacement_rates(rows)
    out = {}
    for pos, members in depth.items():
        toi = sum(r.toi_all_sec for r in members)
        if not toi:
            continue
        hours = sorted(r.toi_all_sec / 3600 for r in members)
        out[pos] = RoleLevel(
            fringe=fringe.get(pos, 0.0),
            depth=sum(r.total for r in members) / toi * 3600,
            depth_hours=hours[len(hours) // 2],
        )
    return out


def with_role_replacement(
    rows: list[GarRow], levels: dict[str, RoleLevel], share: float = 1.0
) -> list[GarRow]:
    """Rows with replacement set by role: fringe rate up to the depth regulars' hours
    (times share, for a season under way), the depth rate beyond them. The depth rate
    only ever raises the bar (never below the fringe rate)."""
    out = []
    for r in rows:
        lv = levels.get(r.position_group)
        if lv is None:
            out.append(r)
            continue
        hours = r.toi_all_sec / 3600
        base = min(hours, lv.depth_hours * share)
        repl = lv.fringe * base + max(lv.depth, lv.fringe) * (hours - base)
        out.append(replace(r, replacement=round(repl, 4), gar=round(r.total - repl, 4)))
    return out
