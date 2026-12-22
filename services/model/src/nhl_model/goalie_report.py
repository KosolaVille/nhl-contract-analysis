"""`nhl-model goalie-study`: prints the goalie study and next-contract list. Read-only.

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
from nhl_model.breakeven import cap_path, next_season
from nhl_model.features import age_on
from nhl_model.goalies import DANGERS, GoalieBySeason, GoalieSeason, fit_shrinkage
from nhl_model.next_contract import MAX_TERM, fa_status
from nhl_model.pipeline import GoalieRun
from nhl_model.valuation import signing_season

COLUMNS = {"low_danger": "lowDanger", "medium_danger": "mediumDanger", "high_danger": "highDanger"}
TRUST = (0.5, 0.7)
FIRST_TEST = 20142015  # targets from 2011-12: three seasons of outcomes before the first test
K_MULT = 1.0  # the prior as estimated: a multiplier picked by backtest would look ahead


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


def print_study(
    seasons: GoalieBySeason, births: dict[int, date], show=print
) -> tuple[float, float]:
    """Complete seasons only. Returns the lasting talent variance and xG faced per game."""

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
    return cov.value, xg_game


def print_next(
    seasons: GoalieBySeason,
    current: list[GoalieSeason],
    progress: float,
    births: dict[int, date],
    run: GoalieRun,
    contracts: list[dict],
    caps: dict[int, tuple[float, float]],
    target: int,
    names: dict[int, str],
    lasting_var: float,
    xg_game: float,
    show=print,
) -> None:
    """seasons: complete ones; current: the season under way (target)."""

    def age_of(pid: int, sid: int) -> float | None:
        return age_on(births.get(pid), sid)

    drift = {
        sid: sum(r.gsax(d) for r in rs for d in DANGERS) / sum(sum(r.xg.values()) for r in rs)
        for sid, rs in seasons.items()
    }
    show(
        "\n(league goals prevented % by season, centred away below: "
        + " ".join(f"{str(s)[2:4]}:{100 * v:+.0f}" for s, v in drift.items())
        + ")"
    )
    seasons = gn.centred(seasons)
    current = gn.centred({target: current})[target] if current else []
    targets = [s for s in sorted(seasons) if sum(p < s for p in seasons) >= 3]
    shrink = gn.shrinkage_before(seasons, K_MULT)
    rows = gn.outcomes(seasons, age_of, shrink, targets)
    fade = gn.fit_fade(rows)
    team = {sid: gn.team_xg(rs) for sid, rs in seasons.items()}
    recent = [team[s] for s in sorted(team)[-3:]]
    scale = sum(recent) / len(recent)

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
    tests = gn.test_fade(rows, scale, FIRST_TEST)
    for t in tests:
        show(
            f"  {t.years} y {t.role:<8} n={t.n:<4} error flat {t.mae_flat:5.2f}  fading "
            f"{t.mae_plain:5.2f}  + edge {t.mae_fade:5.2f} | bias flat {t.bias_flat:+5.2f}  fading {t.bias_fade:+5.2f}"
            f" | sd {t.sd:.1f}"
        )

    sh = fit_shrinkage(seasons, K_MULT)
    fades: dict[int, gn.Fade] = {}
    every = seasons | ({target: current} if current else {})
    team_all = {sid: gn.team_xg(rs) for sid, rs in every.items()}
    deals = []
    for c in contracts:
        pid, s = c["player_id"], signing_season(c["signing_date"], c["start_season"])
        age = age_of(pid, s)
        if c["signing_status"] not in ("UFA", "RFA") or s not in caps or age is None:
            continue
        p = gn.level({k: v for k, v in seasons.items() if k < s}, pid, s, shrink(s), team_all)
        if p is None:
            continue
        cap, low = caps[s]
        if s not in fades:
            fades[s] = gn.fit_fade([o for o in rows if o.target + o.h * 10001 < s])
        wait = c["start_season"] // 10000 - s // 10000  # signed a year ahead: 1
        years = range(wait, wait + c["length_years"])
        goals = scale * sum(fades[s].gar_share(p, age, h) for h in years) / len(years)
        rfa = c["signing_status"] == "RFA"
        pct = float(c["cap_hit"]) / cap
        deals.append(gn.GoalieDeal(pid, pct, len(years), age + wait, rfa, p, goals, low / cap))
    cap_now, low_now = caps[target]
    dt = gn.test_deals(deals, low_now / cap_now)
    market = gn.goal_price(deals) if dt else None
    if market is None or market.price_pct <= 0:
        show(
            f"\nI. {len(deals)} goalie deals with a history: too few, or no positive price per goal: no list"
        )
        return
    show(
        f"\nI. Market guess, leave one player out: n={dt.n}, error {dt.mae_fit:.2%} of the cap "
        f"(price per faded goal {dt.mae_price:.2%}, status average {dt.mae_mean:.2%}); "
        f"term {dt.mae_term:.2f} y (status average {dt.mae_term_mean:.2f})"
    )
    fit = gn.fit_deals(deals)
    show(
        f"  price per goal, fading counted: {market.price_pct * cap_now:,.0f} $ "
        f"(the valuation's flat goals: {run.market.price_pct * cap_now:,.0f} $)"
    )

    first = next_season(target)
    path = cap_path(caps, first, MAX_TERM)
    cap1, low1 = path[0][1], path[0][2]
    sds = {(t.role, t.years): t.sd_next or t.sd for t in tests}
    # Under way: project this season and start a year on. Complete: project the next one.
    start = 1 if current else 0
    ref = target if start else first
    signed = {c["player_id"]: c for c in contracts if c["start_season"] == first}
    year = target // 10000
    ending = [c for c in contracts if c["start_season"] // 10000 + c["length_years"] - 1 == year]
    show(
        f"\nJ. Goalies whose contract ends after {target} ({len(ending)}), first year {first}, "
        f"cap {cap1:,.0f}. M$ per year"
    )
    show(
        "  name | status | age 1st yr | cap hit now | share | edge % (raw %) | signal | games 3y+ "
        "| workload left in 3 y | GAR y1 | worth by term 1-6 | best term: worth | 50 % range (approx) | market guess x term | signed"
    )
    out = []
    for c in ending:
        pid = c["player_id"]
        born = births.get(pid)
        p = gn.level(every, pid, ref, sh, team_all, progress if start else 0.0)
        if p is None:
            out.append((0.0, f"  {names.get(pid, pid)} | no NHL seasons to judge from"))
            continue
        age = age_of(pid, ref)
        july = (date(year + 1, 7, 1) - born).days / 365.25 if born else None
        status = fa_status(c["expiry_status"], july)
        w = gn.worth(p, age, fade, scale, path, market, start)
        n = w.best_term
        role = "starter" if p.share >= gn.STARTER_SHARE else "backup"
        sd = sds.get((role, min(n, 5))) or sds.get((role, 1), 0.0)
        half = 0.674 * sd * market.price_pct * cap1
        pct, term = fit.predict(p, (age or 28) + start, status == "RFA", low1 / cap1)
        ext = signed.get(pid)
        games = p.seen_xg / xg_game
        out.append(
            (
                w.aav[n] - pct * cap1,
                f"  {names.get(pid, pid)} | {status}{'' if c['expiry_status'] else '?'} | "
                f"{age + start if age else 0:.1f} | {float(c['cap_hit']) / 1e6:.2f} | {p.share:.2f} | "
                f"{100 * p.edge:+.1f} ({100 * p.raw_edge:+.1f}) | "
                f"{gs.reliability(p.seen_xg, lasting_var):.0%} | {games:.0f} | "
                f"{gn.kept_after(fade, p, age, 3):.0%} | "
                f"{w.gar[0]:.1f} | "
                + " ".join(f"{w.aav[k] / 1e6:.1f}" for k in range(1, 7))
                + f" | {n} y: {w.aav[n] / 1e6:.2f} | "
                f"{max(low1, w.aav[n] - half) / 1e6:.1f}-{(w.aav[n] + half) / 1e6:.1f} | "
                f"{pct * cap1 / 1e6:.2f} x {term:.1f} | "
                + (f"{float(ext['cap_hit']) / 1e6:.2f} x {ext['length_years']}" if ext else "-"),
            )
        )
    for _, line in sorted(out, key=lambda x: -x[0]):
        show(line)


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
) -> None:
    old, old_births, old_names = history
    under_way = progress is not None and 0 < progress < 1 and target in db_seasons
    seasons = {**old, **db_seasons}
    current = seasons.pop(target, []) if under_way else []
    seasons = {s: r for s, r in sorted(seasons.items()) if s <= target}
    everyone = {**old_births, **births}
    lasting, xg_game = print_study(seasons, everyone, show)
    mine = [c for c in contracts if c["player_id"] in goalie_ids]
    print_next(
        seasons,
        current,
        progress or 0.0,
        everyone,
        run,
        mine,
        caps,
        target,
        {**old_names, **names},
        lasting,
        xg_game,
        show,
    )
