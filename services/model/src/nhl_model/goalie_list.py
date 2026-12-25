"""Goalies on the upcoming free agents list: deserved and likely next contract.

Everything here is pure. The method is goalie_next's; this module puts it together for the
goalies whose contracts end, for `nhl-model goalie-study` (prints) and `nhl-model value`
(saves).

How workload and level fade needs seasons back to 2008-09 and the birth dates of retired
goalies. The database has neither, and without the retired the older ages would read too
well. So the fade is fitted by `goalie-study --history DIR --save-fade` and kept in
goalie_fade.json. The file holds one fit per season, each from earlier seasons only: a deal
signed in 2021 is judged with what was known in 2021.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from nhl_model import goalie_next as gn
from nhl_model.breakeven import cap_path, next_season
from nhl_model.features import age_on
from nhl_model.goalies import GoalieBySeason, Shrinkage
from nhl_model.next_contract import (
    MAX_TERM,
    Deserved,
    DeservedYear,
    Extension,
    Likely,
    NextContract,
    fa_status,
)
from nhl_model.valuation import Market, signing_season

FADE_FILE = Path(__file__).with_name("goalie_fade.json")
FIRST_TEST = 20142015  # targets from 2011-12: three seasons of outcomes before the first test
FIRST_KEPT = 20162017  # the file starts here: the database's first season is 2015-16
Z50 = 0.674


@dataclass(frozen=True)
class Known:
    """What the seasons before a given one had taught."""

    prior: gn.Prior
    fade: gn.Fade


@dataclass(frozen=True)
class FadeStudy:
    before: dict[int, Known]  # season -> fitted on earlier seasons only
    miss: dict[tuple[str, int], float]  # role, years -> sd of the yearly goals' error
    xg_game: float  # expected goals faced per game played
    last_season: int  # the last complete season in the fit

    def at(self, season: int) -> Known | None:
        """The fit as of season; the latest one if the file has not been refitted since."""
        got = [s for s in self.before if s <= season]
        return self.before[max(got)] if got else None


def goalie_scale(seasons: GoalieBySeason) -> float:
    """Expected goals an average team faces in a season, over the last three."""
    recent = [gn.team_xg(seasons[s]) for s in sorted(seasons)[-3:]]
    return sum(recent) / len(recent)


def fit_study(
    seasons: GoalieBySeason,
    age_of: Callable[[int, int], float | None],
) -> tuple[FadeStudy, list[gn.Outcome], list[gn.FadeTest]]:
    """seasons: complete ones, already centred."""
    targets = [s for s in sorted(seasons) if sum(p < s for p in seasons) >= 3]
    prior_before = gn.prior_before(seasons)
    rows = gn.outcomes(seasons, age_of, prior_before, targets)
    tests = gn.test_fade(rows, goalie_scale(seasons), FIRST_TEST)
    last = max(seasons)
    before = {}
    for s in [*sorted(seasons), next_season(last)]:
        known = [o for o in rows if o.target + o.h * 10001 < s]
        if s >= FIRST_KEPT and known:
            before[s] = Known(prior_before(s), gn.fit_fade(known))
    every = [r for rs in seasons.values() for r in rs]
    study = FadeStudy(
        before,
        {(t.role, t.years): t.sd_next or t.sd for t in tests},
        sum(sum(r.xg.values()) for r in every) / sum(r.games for r in every),
        last,
    )
    return study, rows, tests


def _cell(key: tuple[str, tuple[int, int] | None, int]) -> str:
    role, band, h = key
    return f"{role} {band[0]}-{band[1]} {h}" if band else f"{role} all {h}"


def _uncell(text: str) -> tuple[str, tuple[int, int] | None, int]:
    role, band, h = text.split(" ")
    if band == "all":
        return role, None, int(h)
    lo, hi = band.split("-")
    return role, (int(lo), int(hi)), int(h)


def dump_study(s: FadeStudy) -> str:
    """JSON, rounded: aggregates only, no goalie by name."""

    def r(x: float) -> float:
        return round(x, 5)

    def known(k: Known) -> dict:
        return {
            "mean": {d: r(v) for d, v in k.prior.sh.mean.items()},
            "k": {d: round(v, 1) for d, v in k.prior.sh.k.items()},
            "replacement": {d: r(v) for d, v in k.prior.sh.replacement.items()},
            "lasting": round(k.prior.lasting, 8),
            # cell: share of the workload kept, goalies behind it, their usual edge and share
            "kept": {
                _cell(c): [r(v), n, r(k.fade.usual[c]), r(k.fade.centre[c])]
                for c, (v, n) in k.fade.kept.items()
            },
            "slope": {str(h): r(v) for h, v in k.fade.slope.items()},
            "push": {str(h): r(v) for h, v in k.fade.push.items()},
        }

    data = {
        "source": "Fitted on MoneyPuck.com goalie seasons by `nhl-model goalie-study`",
        "last_season": s.last_season,
        "xg_game": r(s.xg_game),
        "miss": {f"{role} {n}": round(v, 3) for (role, n), v in s.miss.items()},
        "before": {str(sid): known(k) for sid, k in sorted(s.before.items())},
    }
    head = {k: v for k, v in data.items() if k != "before"}
    lines = [f" {json.dumps(k)}: {json.dumps(v)}," for k, v in head.items()]
    seasons = [f"  {json.dumps(k)}: {json.dumps(v)}" for k, v in data["before"].items()]
    return "\n".join(["{", *lines, ' "before": {', ",\n".join(seasons), " }", "}"]) + "\n"


def parse_study(text: str) -> FadeStudy:
    data = json.loads(text)

    def known(k: dict) -> Known:
        cells = {_uncell(c): v for c, v in k["kept"].items()}
        return Known(
            gn.Prior(Shrinkage(k["mean"], k["k"], k["replacement"]), k["lasting"]),
            gn.Fade(
                {c: (v, n) for c, (v, n, _, _) in cells.items()},
                {int(h): v for h, v in k["slope"].items()},
                {int(h): v for h, v in k["push"].items()},
                {c: e for c, (_, _, e, _) in cells.items()},
                {c: x for c, (_, _, _, x) in cells.items()},
            ),
        )

    miss = {}
    for key, v in data["miss"].items():
        role, n = key.split(" ")
        miss[(role, int(n))] = v
    return FadeStudy(
        {int(s): known(k) for s, k in data["before"].items()},
        miss,
        data["xg_game"],
        data["last_season"],
    )


def load_study(path: Path = FADE_FILE) -> FadeStudy | None:
    return parse_study(path.read_text(encoding="utf-8")) if path.exists() else None


@dataclass(frozen=True)
class GoalieBasis:
    """What a goalie's numbers stand on, shown next to them."""

    games: int  # NHL games in the seasons used
    signal: float  # the weight his own results get; the rest goes to the league average
    low: float  # about half of such goalies end up worth between low and high
    high: float


@dataclass(frozen=True)
class GoalieNext:
    contract: NextContract
    basis: GoalieBasis
    level: gn.Level
    worth: gn.Worth
    age_now: float | None  # in the season projected for


@dataclass(frozen=True)
class GoalieList:
    rows: list[GoalieNext]
    unseen: list[int]  # contracts end, no NHL season to judge from
    n_deals: int
    test: gn.DealTest | None  # None: too few deals to price, no rows
    market: Market | None


def signed_deals(
    seasons: GoalieBySeason,
    team: dict[int, float],
    contracts: list[dict],
    caps: dict[int, tuple[float, float]],
    age_of: Callable[[int, int], float | None],
    study: FadeStudy,
    scale: float,
) -> list[gn.GoalieDeal]:
    """The signed UFA/RFA deals, each as it looked when it was signed."""
    deals = []
    for c in contracts:
        pid, s = c["player_id"], signing_season(c["signing_date"], c["start_season"])
        age, known = age_of(pid, s), study.at(s)
        if c["signing_status"] not in ("UFA", "RFA") or s not in caps:
            continue
        if age is None or known is None:
            continue
        p = gn.level({k: v for k, v in seasons.items() if k < s}, pid, s, known.prior, team)
        if p is None:
            continue
        cap, low = caps[s]
        wait = c["start_season"] // 10000 - s // 10000  # signed a year ahead: 1
        years = range(wait, wait + c["length_years"])
        goals = scale * sum(known.fade.gar_share(p, age, h) for h in years) / len(years)
        rfa = c["signing_status"] == "RFA"
        pct = float(c["cap_hit"]) / cap
        deals.append(gn.GoalieDeal(pid, pct, len(years), age + wait, rfa, p, goals, low / cap))
    return deals


def _expiring(contracts: list[dict], year: int) -> list[dict]:
    """One contract per goalie: if two of his end now, the later-starting one."""
    out: dict[int, dict] = {}
    for c in contracts:
        if c["start_season"] // 10000 + c["length_years"] - 1 != year:
            continue
        seen = out.get(c["player_id"])
        if seen is None or c["start_season"] > seen["start_season"]:
            out[c["player_id"]] = c
    return list(out.values())


def goalie_next_contracts(
    seasons: GoalieBySeason,
    contracts: list[dict],
    births: dict[int, date],
    caps: dict[int, tuple[float, float]],
    target: int,
    progress: float | None,
    study: FadeStudy,
) -> GoalieList:
    """seasons: as loaded, the season under way included. contracts: goalies' only."""

    def age_of(pid: int, sid: int) -> float | None:
        return age_on(births.get(pid), sid)

    a = progress or 0.0
    under_way = 0 < a < 1 and target in seasons
    every = gn.centred({s: r for s, r in seasons.items() if s <= target})
    complete = {s: r for s, r in every.items() if not (under_way and s == target)}
    team = {s: gn.team_xg(r) for s, r in every.items()}
    if not complete:
        return GoalieList([], [], 0, None, None)
    scale = goalie_scale(complete)
    deals = signed_deals(complete, team, contracts, caps, age_of, study, scale)
    cap_now, low_now = caps[target]
    test = gn.test_deals(deals, low_now / cap_now)
    market = gn.goal_price(deals) if test else None
    first = next_season(target)
    # Target not over yet: project it and start a year on. Complete: project the next season.
    start = 0 if target in complete else 1
    ref = target if start else first
    known = study.at(ref)
    if market is None or market.price_pct <= 0 or known is None:
        return GoalieList([], [], len(deals), None, None)

    fit = gn.fit_deals(deals)
    path = cap_path(caps, first, MAX_TERM)
    cap1, low1 = path[0][1], path[0][2]
    signed = {
        c["player_id"]: c
        for c in contracts
        if c["start_season"] == first and c["signing_status"] != "ELC"
    }
    year = target // 10000
    rows, unseen = [], []
    for c in _expiring(contracts, year):
        pid, born = c["player_id"], births.get(c["player_id"])
        p = gn.level(every, pid, ref, known.prior, team, a if under_way else 0.0)
        if p is None:
            unseen.append(pid)
            continue
        age = age_of(pid, ref)
        july = round((date(year + 1, 7, 1) - born).days / 365.25, 2) if born else None
        status = fa_status(c.get("expiry_status"), july)
        w = gn.worth(p, age, known.fade, scale, path, market, start, a if under_way else 0.0)
        starter = known.fade.starter_weight(p.share, age, 0)
        sd = sum(
            part * (study.miss.get((role, min(w.best_term, 5))) or study.miss.get((role, 1), 0.0))
            for role, part in (("starter", starter), ("backup", 1 - starter))
        )
        half = Z50 * sd * market.price_pct * cap1
        aav = w.aav[w.best_term]
        pct, term = fit.predict(p, (age or 28) + start, status == "RFA", low1 / cap1)
        ext = signed.get(pid)
        contract = NextContract(
            player_id=pid,
            contract_id=c["contract_id"],
            position_group="G",
            status=status,
            age=age_on(born, first),
            deserved=Deserved(
                [
                    DeservedYear(sid, cap, g, v)
                    for (sid, cap, _), g, v in zip(path, w.gar, w.value, strict=True)
                ],
                w.aav,
                w.best_term,
            ),
            likely=Likely(pct, pct * cap1, round(term), []),
            extension=Extension(
                ext["contract_id"],
                float(ext["cap_hit"]),
                ext["length_years"],
                float(ext["cap_hit"]) / cap1,
            )
            if ext
            else None,
        )
        games = sum(
            r.games
            for sid, rs in every.items()
            if ref - 3 * 10001 <= sid <= ref
            for r in rs
            if r.player_id == pid
        )
        basis = GoalieBasis(games, p.signal, max(low1, aav - half), aav + half)
        rows.append(GoalieNext(contract, basis, p, w, age))
    return GoalieList(rows, unseen, len(deals), test, market)
