"""How a projection ages over the later years of a contract. Pure functions, plus the file.

aging_curve() in aging.py averages how players changed from one season to the next. Used for
contract years ahead it is off in three ways: it knows only players who are still in the
league, it leaves out those who lost their place, and it was never fitted on top of the
projection it is added to, which is already pulled toward the average.

Here the step per year of age is fitted on the question the contract views ask. For every
past season b the model's own projection is made from seasons up to b only, and compared
with what the player then did 1 to 6 seasons later:

    actual GAR of season b+1+k, over 82 games, 0 if he was not in the league
    ---------------------------------------------------------------------------  - projected
                         his projected hours a season                              GAR/60

regressed per position, weighted by hours, on the sum of the k yearly steps. A step is a
line in age that may bend at KNOT. The constant is the projection's own error in its first
season; it is fitted so that the steps do not absorb it, and then left out.

Fit it with `nhl-model aging-fit`: the database holds neither the seasons before 2015-16 nor
the birth dates of retired players. later_years.json keeps one curve per target season, each
from seasons before it only.
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np

from nhl_model.aging import AGE_RANGE, Curve
from nhl_model.backtest import GarBySeason, reliability_before, shrunk_projector
from nhl_model.breakeven import next_season
from nhl_model.features import (
    FULL_SEASON_GAMES,
    SEASON_WEIGHTS,
    age_on,
    position_group,
    previous_seasons,
)
from nhl_model.gar import GarRow, SituationRow, SkaterSeason, season_gar

CURVE_FILE = Path(__file__).with_name("later_years.json")
KNOT = 30  # the yearly step may change its slope here
MIN_BASE_SEC = 36_000  # 600 minutes in the season the projection is made after
MAX_YEARS = 5  # seasons after the first projected one
MIN_SEASONS = 3  # a projection is judged only when this many seasons came before it
MIN_SAMPLES = 200  # per position; fewer give no curve
# Games a team played in the shortened seasons (2019-20: the average team).
SHORT_SEASONS = {20122013: 48.0, 20192020: 69.5, 20202021: 56.0}


@dataclass(frozen=True)
class Later:
    """One projection held against one later season."""

    base: int  # last season the projection knew
    season: int
    position_group: str
    age: int  # in the first projected season, base + 1
    years: int  # seasons after the first projected one
    hours: float  # a season, over 82 games
    miss: float  # actual GAR per projected hour less the projected GAR per 60


def _full(season: int) -> float:
    return FULL_SEASON_GAMES / SHORT_SEASONS.get(season, FULL_SEASON_GAMES)


def later_seasons(gar: GarBySeason, births: dict[int, date]) -> list[Later]:
    """Complete seasons only."""
    index = {sid: {r.player_id: r for r in rows} for sid, rows in gar.items()}
    out = []
    for n, base in enumerate(sorted(gar), start=1):
        first = next_season(base)
        if n < MIN_SEASONS or first not in index:
            continue
        weight = dict(zip(previous_seasons(first), SEASON_WEIGHTS, strict=True))
        project = shrunk_projector(reliability_before(gar, first))
        history: dict[int, list[GarRow]] = defaultdict(list)
        for sid in reversed(previous_seasons(first)):
            for r in gar.get(sid, []):
                history[r.player_id].append(r)
        for r in gar[base]:
            born = births.get(r.player_id)
            if born is None or r.toi_all_sec * _full(base) < MIN_BASE_SEC:
                continue
            h = history[r.player_id]
            # Weighted as the projection weights his ice time.
            hours = sum(weight[x.season_id] * x.toi_all_sec * _full(x.season_id) for x in h)
            hours /= sum(weight[x.season_id] for x in h) * 3600
            rate = project(h, first)
            season = first
            for years in range(MAX_YEARS + 1):
                if season not in index:
                    break
                then = index[season].get(r.player_id)
                actual = then.gar * _full(season) if then else 0.0
                out.append(
                    Later(
                        base,
                        season,
                        r.position_group,
                        int(age_on(born, first)),
                        years,
                        hours,
                        actual / hours - rate,
                    )
                )
                season = next_season(season)
    return out


def _terms(age: int) -> tuple[float, float, float]:
    """A yearly step at this age is the dot product of these and the coefficients."""
    return 1.0, (age - KNOT) / 5, max(age - KNOT, 0) / 5


def _path(age: int, years: int) -> list[float]:
    steps = [_terms(age + i) for i in range(years)]
    return [sum(t[j] for t in steps) for j in range(3)]


def fit_steps(rows: Iterable[Later]) -> Curve:
    """The expected change in GAR per 60 from each age to the next, per position."""
    curve: Curve = {}
    rows = list(rows)
    for pos in ("F", "D"):
        own = [r for r in rows if r.position_group == pos]
        if len(own) < MIN_SAMPLES or not any(r.years for r in own):
            curve[pos] = {}
            continue
        # Sum of the yearly steps he has taken since the first projected season.
        x = np.array([[1.0, *_path(r.age, r.years)] for r in own])
        root = np.sqrt([r.hours for r in own])
        coef = np.linalg.lstsq(x * root[:, None], np.array([r.miss for r in own]) * root)[0]
        curve[pos] = {a: float(np.dot(_terms(a), coef[1:])) for a in AGE_RANGE}
    return curve


def fit_before(rows: list[Later], targets: Iterable[int]) -> dict[int, Curve]:
    """target season -> the curve as it could have been fitted before that season."""
    return {t: fit_steps(r for r in rows if r.season < t) for t in targets}


# ------------------------------------------------------------------------- the file


def dump_curves(curves: dict[int, Curve]) -> str:
    seasons = [
        f'  "{sid}": '
        + json.dumps({p: [round(steps[a], 5) for a in AGE_RANGE] for p, steps in c.items()})
        for sid, c in sorted(curves.items())
        if all(c.values())
    ]
    head = {
        "source": "Fitted on NHL.com and MoneyPuck.com skater seasons by `nhl-model aging-fit`",
        "ages": [AGE_RANGE.start, AGE_RANGE.stop - 1],
    }
    lines = [f" {json.dumps(k)}: {json.dumps(v)}," for k, v in head.items()]
    return "\n".join(["{", *lines, ' "before": {', ",\n".join(seasons), " }", "}"]) + "\n"


def parse_curves(text: str) -> dict[int, Curve]:
    data = json.loads(text)
    start = data["ages"][0]
    return {
        int(sid): {pos: dict(enumerate(steps, start)) for pos, steps in c.items()}
        for sid, c in data["before"].items()
    }


def curve_for(target: int, curves: dict[int, Curve]) -> Curve | None:
    """The newest curve that knows nothing of the target season or later."""
    known = [sid for sid in curves if sid <= target]
    return curves[max(known)] if known else None


def load_curves(path: Path = CURVE_FILE) -> dict[int, Curve]:
    return parse_curves(path.read_text(encoding="utf-8"))


# ------------------------------------------------- seasons the database does not have


def read_history(folder: Path) -> tuple[GarBySeason, dict[int, date]]:
    """GAR from MoneyPuck's older skaters.csv files, saved as mp_skaters_YYYY.csv, and birth
    dates from its players_lookup.csv, which has retired players too."""
    gar: GarBySeason = {}
    paths = sorted(folder.glob("mp_skaters_[0-9][0-9][0-9][0-9].csv"))
    if not paths:
        raise FileNotFoundError(f"no mp_skaters_YYYY.csv in {folder}")
    for path in paths:
        year = int(path.stem[-4:])
        by_player: dict[int, dict[str, dict]] = defaultdict(dict)
        with path.open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                by_player[int(r["playerId"])][r["situation"]] = r
        sid = year * 10000 + year + 1
        rows = [_skater(pid, sid, s) for pid, s in by_player.items() if "all" in s]
        gar[sid] = season_gar([r for r in rows if r is not None])
    births = {}
    with (folder / "players_lookup.csv").open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["birthDate"]:
                births[int(r["playerId"])] = date.fromisoformat(r["birthDate"][:10])
    return gar, births


def _skater(player_id: int, season: int, by_situation: dict[str, dict]) -> SkaterSeason | None:
    """The fields GAR reads, as repository.load_skater_seasons takes them from the database."""
    d = by_situation["all"]
    pos = position_group(d["position"])
    if pos is None:
        return None
    return SkaterSeason(
        player_id=player_id,
        season_id=season,
        team=d["team"],
        position_group=pos,
        toi_all_sec=float(d["icetime"]),
        situations={
            s: SituationRow(
                float(by_situation[s]["icetime"]),
                float(by_situation[s]["OnIce_F_xGoals"]),
                float(by_situation[s]["OnIce_A_xGoals"]),
                float(by_situation[s]["OnIce_A_highDangerxGoals"]),
            )
            for s in ("5on5", "5on4", "4on5")
            if s in by_situation
        },
        goals=float(d["I_F_goals"]),
        xgoals=float(d["I_F_xGoals"]),
        penalties_drawn=float(d["penaltiesDrawn"]),
        penalties_taken=float(d["penalties"]),
        takeaways=float(d["I_F_takeaways"]),
        giveaways=float(d["I_F_giveaways"]),
        primary_assists=float(d["I_F_primaryAssists"]),
    )
