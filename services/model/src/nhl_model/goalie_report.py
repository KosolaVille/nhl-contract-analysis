"""`nhl-model goalie-study`: prints the goalie study and next-contract list. It never writes
to the database.

--history DIR adds what the database lacks, from files: MoneyPuck's older season summaries
(mp_goalies_YYYY.csv, as downloaded from moneypuck.com/data.htm) and births.csv (player_id,
name, birth_date) for goalies who no longer play. Without the retired goalies' birth dates
the older ages hold only those good enough to still be around, so the age tables would lie.
"""

from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

from nhl_model import goalie_next as gn
from nhl_model import goalie_study as gs
from nhl_model.features import age_on
from nhl_model.goalie_list import (
    FIRST_TEST,
    FadeStudy,
    GoalieList,
    fit_study,
    goalie_next_contracts,
)
from nhl_model.goalies import DANGERS, GoalieBySeason, GoalieSeason
from nhl_model.pipeline import GoalieRun

COLUMNS = {"low_danger": "lowDanger", "medium_danger": "mediumDanger", "high_danger": "highDanger"}
TRUST = (0.5, 0.7)


def read_history(folder: Path) -> tuple[GoalieBySeason, dict[int, date], dict[int, str]]:
    seasons: GoalieBySeason = {}
    for path in sorted(folder.glob("mp_goalies_[0-9][0-9][0-9][0-9].csv")):
        year = int(path.stem[-4:])
        sid = year * 10000 + year + 1
        with path.open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                if r["situation"] != "all" or float(r["icetime"]) <= 0:
                    continue
                seasons.setdefault(sid, []).append(
                    GoalieSeason(
                        player_id=int(r["playerId"]),
                        season_id=sid,
                        team=r["team"],
                        toi_sec=float(r["icetime"]),
                        games=int(float(r["games_played"])),
                        xg={d: float(r[f"{c}xGoals"]) for d, c in COLUMNS.items()},
                        goals={d: float(r[f"{c}Goals"]) for d, c in COLUMNS.items()},
                    )
                )
    births, names = {}, {}
    if (folder / "births.csv").exists():
        with (folder / "births.csv").open(encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                if r["birth_date"]:
                    births[int(r["player_id"])] = date.fromisoformat(r["birth_date"][:10])
                    names[int(r["player_id"])] = r["name"]
    return seasons, births, names


def _est(e: gs.Estimate | None, unit: float = 100.0) -> str:
    if e is None:
        return "too few"
    return (
        f"{e.value * unit:+6.1f} ({e.low * unit:+.1f}..{e.high * unit:+.1f})"
        f"  n={e.n}, goalies={e.goalies}"
    )


def _band(b: tuple[int, int]) -> str:
    return f"<{b[1]}" if b[0] == 0 else f"{b[0]}+" if b[1] == 99 else f"{b[0]}-{b[1] - 1}"


def print_study(seasons: GoalieBySeason, births: dict[int, date], show=print) -> None:
    """Complete seasons only."""

    def age_of(pid: int, sid: int) -> float | None:
        return age_on(births.get(pid), sid)

    rows = gs.lines(seasons, age_of)
    unknown = sum(r.age is None for r in rows)
    show(
        f"goalie seasons with {gs.MIN_XG:.0f}+ xG faced: {len(rows)}, "
        f"{min(seasons)}..{max(seasons)}, {len({r.player_id for r in rows})} goalies, "
        f"age unknown {unknown}"
    )
    games = sum(r.games for rs in seasons.values() for r in rs)
    xg_game = sum(sum(r.xg.values()) for rs in seasons.values() for r in rs) / games
    show(f"xG faced per game played: {xg_game:.2f}; unit below: % of goals prevented")

    def pid(r):
        return r.player_id

    def pid1(p):
        return p.first.player_id

    show("\nA. Level by age (survivors only), 90 % interval")
    for b, rs in gs.by_band(rows, lambda r: r.age).items():
        show(f"  {_band(b):>6} {_est(gs.bootstrap(rs, pid, gs.mean_rate))}")
    aged = [r for r in rows if r.age is not None]
    for cut in (30, 33):
        show(
            f"  under {cut} {_est(gs.bootstrap([r for r in aged if r.age < cut], pid, gs.mean_rate))}"
        )
        show(
            f"  {cut}+      {_est(gs.bootstrap([r for r in aged if r.age >= cut], pid, gs.mean_rate))}"
        )

        def gap(rs, cut=cut):
            a = gs.mean_rate([r for r in rs if r.age >= cut])
            b = gs.mean_rate([r for r in rs if r.age < cut])
            return None if a is None or b is None else a - b

        show(f"  {cut}+ less under {cut}: {_est(gs.bootstrap(aged, pid, gap))}")

    ps = gs.pairs(rows)
    show("\nB. Change to the next season, the same goalie, by age in the first season")
    bands = gs.by_band(ps, lambda p: p.first.age)
    for b, xs in bands.items():
        show(f"  {_band(b):>6} {_est(gs.bootstrap(xs, pid1, gs.mean_change))}")

    show("\nC. Swing between seasons (sd of the change): seen | chance removed (+ = real)")
    for b, xs in bands.items():
        raw = gs.raw_swing(xs)
        show(
            f"  {_band(b):>6} seen {100 * raw if raw else 0:5.1f} | "
            f"{_est(gs.bootstrap(xs, pid1, gs.swing))}"
        )
    show(f"  all    seen {100 * gs.raw_swing(ps):5.1f} | {_est(gs.bootstrap(ps, pid1, gs.swing))}")

    def swing_gap(xs, cut=30):
        a = gs.swing([p for p in xs if p.first.age >= cut])
        b = gs.swing([p for p in xs if p.first.age < cut])
        return None if a is None or b is None else a - b

    aged_ps = [p for p in ps if p.first.age is not None]
    show(f"  30+ less under 30: {_est(gs.bootstrap(aged_ps, pid1, swing_gap))}")
    show("  good-bad-good or bad-good-bad in three seasons running (coin flips: 25 %):")
    for name, lo, hi in (("under 27", 0, 27), ("27-32", 27, 33), ("33+", 33, 99), ("all", 0, 99)):
        share = gs.flip_share([r for r in aged if lo <= r.age < hi])
        show(f"    {name:<9} {100 * share:.0f} %" if share is not None else f"    {name} too few")

    show("\nD. How long a verdict lasts: correlation of seasons h years apart")
    for lag in range(1, 6):
        e = gs.bootstrap(gs.pairs(rows, lag), pid1, gs.correlation)
        show(
            f"  {lag} y {e.value:+.2f} ({e.low:+.2f}..{e.high:+.2f})  n={e.n}"
            if e
            else f"  {lag} y too few"
        )

    one = gs.talent_var(rows)
    cov = gs.bootstrap(ps, pid1, gs.covariance)
    show("\nE. How much data: talent sd (one season's true level) and the part that lasts")
    show(f"  one season's true level sd {100 * max(one, 0) ** 0.5:.1f} %")
    show(
        f"  lasting part sd {100 * max(cov.value, 0) ** 0.5:.1f} % "
        f"({100 * max(cov.low, 0) ** 0.5:.1f}..{100 * max(cov.high, 0) ** 0.5:.1f})"
    )
    for share in TRUST:
        parts = []
        for v in (cov.value, cov.low, cov.high):
            x = gs.xg_needed(share, v)
            parts.append(f"{x:.0f} xG = {x / xg_game:.0f} games" if x else "never")
        show(f"  {share:.0%} signal needs {parts[0]} (range {parts[2]} .. {parts[1]})")
    for g in (25, 50, 100, 150, 200, 300):
        show(f"  after {g:>3} games: {gs.reliability(g * xg_game, cov.value):.0%} signal")

    show("\nF. Top-10 seasons (80+ xG faced): what came next")
    for k in (1, 2, 3):
        t = gs.top_repeat(rows, streak=k)
        if t.n:
            show(
                f"  {k} in a row: n={t.n}, top 10 again {t.again / t.n:.0%} (luck {t.chance:.0%}), "
                f"above average {t.above / t.n:.0%}, under 80 xG or gone {t.absent / t.n:.0%}"
            )


def print_next(
    seasons: GoalieBySeason,
    births: dict[int, date],
    run: GoalieRun,
    contracts: list[dict],
    caps: dict[int, tuple[float, float]],
    target: int,
    progress: float | None,
    names: dict[int, str],
    show=print,
) -> FadeStudy:
    """seasons: all, the one under way (target) included. Returns the fade it fitted."""

    def age_of(pid: int, sid: int) -> float | None:
        return age_on(births.get(pid), sid)

    under_way = progress is not None and 0 < progress < 1
    complete = {s: r for s, r in seasons.items() if s < target or (s == target and not under_way)}
    drift = {
        sid: sum(r.gsax(d) for r in rs for d in DANGERS) / sum(sum(r.xg.values()) for r in rs)
        for sid, rs in complete.items()
    }
    show(
        "\n(league goals prevented % by season, centred away below: "
        + " ".join(f"{str(s)[2:4]}:{100 * v:+.0f}" for s, v in drift.items())
        + ")"
    )
    study, _, tests = fit_study(gn.centred(complete), age_of)
    fade = study.before[max(study.before)].fade

    show("\nG. Workload kept h years on, per projected share (gone = 0)")
    for role in ("starter", "backup"):
        for b in (*gn.RET_BANDS, None):
            cells = [fade.kept.get((role, b, h)) for h in range(7)]
            txt = " ".join(f"{c[0]:4.0%}({c[1]})" if c else "   -" for c in cells)
            show(f"  {role:<8}{_band(b) if b else 'all':>6}  {txt}")
    show(
        "  workload kept, extra per +1 % edge: "
        + " ".join(f"{h}y {v / 100:+.0%}" for h, v in fade.push.items())
    )
    show("  projected edge left: " + " ".join(f"{h}y {v:.2f}" for h, v in fade.slope.items()))

    show(f"\nH. Walk-forward test, average yearly goals over n years (from {FIRST_TEST})")
    for t in tests:
        show(
            f"  {t.years} y {t.role:<8} n={t.n:<4} error flat {t.mae_flat:5.2f}  fading "
            f"{t.mae_plain:5.2f}  + edge {t.mae_fade:5.2f} | bias flat {t.bias_flat:+5.2f}  fading {t.bias_fade:+5.2f}"
            f" | sd {t.sd:.1f}"
        )
    print_list(
        goalie_next_contracts(seasons, contracts, births, caps, target, progress, study),
        contracts,
        caps,
        target,
        names,
        fade,
        run,
        show,
    )
    return study


def print_deal_test(got: GoalieList, cap: float, show=print) -> None:
    dt = got.test
    if dt is None:
        show(f"{got.n_deals} goalie deals: too few, or no positive price per goal: no list")
        return
    show(
        f"goalie market guess, leave one player out: n={dt.n}, error {dt.mae_fit:.2%} of the cap "
        f"(price per faded goal {dt.mae_price:.2%}, status average {dt.mae_mean:.2%}); "
        f"term {dt.mae_term:.2f} y (status average {dt.mae_term_mean:.2f}) -> "
        + ("PASSED" if dt.passed else "not passed, likely hidden")
    )
    show(f"  price per goal, fading counted: {got.market.price_pct * cap:,.0f} $")


def print_list(
    got: GoalieList,
    contracts: list[dict],
    caps: dict[int, tuple[float, float]],
    target: int,
    names: dict[int, str],
    fade: gn.Fade,
    run: GoalieRun,
    show=print,
) -> None:
    show("\nI. What the signed deals say")
    print_deal_test(got, caps[target][0], show)
    if got.test is None:
        return
    show(f"  (the valuation's flat goals: {run.market.price_pct * caps[target][0]:,.0f} $)")
    hit = {c["contract_id"]: float(c["cap_hit"]) / 1e6 for c in contracts}
    show(
        f"\nJ. Goalies whose contract ends after {target} ({len(got.rows) + len(got.unseen)}), "
        "M$ per year"
    )
    show(
        "  name | status | age 1st yr | cap hit now | share | edge % (raw %) | signal | games 3y+ "
        "| workload left in 3 y | GAR y1 | worth by term 1-6 | best term: worth | 50 % range (approx) | market guess x term | signed"
    )
    for g in sorted(got.rows, key=lambda g: -g.contract.gap):
        n, p, b = g.contract, g.level, g.basis
        ext, term = n.extension, n.deserved.best_term
        show(
            f"  {names.get(n.player_id, n.player_id)} | {n.status} | {n.age or 0:.1f} | "
            f"{hit[n.contract_id]:.2f} | {p.share:.2f} | "
            f"{100 * p.edge:+.1f} ({100 * p.raw_edge:+.1f}) | {b.signal:.0%} | {b.games} | "
            f"{gn.kept_after(fade, p, g.age_now, 3):.0%} | {g.worth.gar[0]:.1f} | "
            + " ".join(f"{g.worth.aav[k] / 1e6:.1f}" for k in range(1, 7))
            + f" | {term} y: {n.deserved.aav / 1e6:.2f} | {b.low / 1e6:.1f}-{b.high / 1e6:.1f} | "
            f"{n.likely.aav / 1e6:.2f} x {n.likely.term} | "
            + (f"{ext.cap_hit / 1e6:.2f} x {ext.term}" if ext else "-")
        )
    for pid in got.unseen:
        show(f"  {names.get(pid, pid)} | no NHL seasons to judge from")


def report(
    db_seasons: GoalieBySeason,
    history: tuple[GoalieBySeason, dict[int, date], dict[int, str]],
    births: dict[int, date],
    names: dict[int, str],
    run: GoalieRun,
    contracts: list[dict],
    goalie_ids: set[int],
    caps: dict[int, tuple[float, float]],
    target: int,
    progress: float | None,
    show=print,
) -> FadeStudy:
    old, old_births, old_names = history
    under_way = progress is not None and 0 < progress < 1 and target in db_seasons
    seasons = {s: r for s, r in sorted({**old, **db_seasons}.items()) if s <= target}
    everyone = {**old_births, **births}
    print_study({s: r for s, r in seasons.items() if s < target or not under_way}, everyone, show)
    return print_next(
        seasons,
        everyone,
        run,
        [c for c in contracts if c["player_id"] in goalie_ids],
        caps,
        target,
        progress if under_way else None,
        {**old_names, **names},
        show,
    )
