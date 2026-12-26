"""nhl-model features --from-season 20182019 --to-season 20262027
nhl-model gar --from-season 20152016 --to-season 20262027  (current season so far included)
nhl-model backtest
nhl-model calibrate  (do the 90 % ranges hold; does the market fit price unseen deals)
nhl-model value --season 20262027 --with aging_curve,trend
nhl-model game-forecast --season 20262027  (win probabilities of the coming games)"""

from __future__ import annotations

import argparse
import logging
import os
import subprocess
import sys
from dataclasses import asdict, replace
from pathlib import Path

from nhl_core.config import get_settings
from nhl_core.db import connect

from nhl_model import (
    bet_fit,
    game_fit,
    game_forecast,
    goalie_list,
    goalie_report,
    later_years,
    playoff_test,
    rapm,
    season_outlook,
)
from nhl_model.aging import candidates
from nhl_model.backtest import (
    compare,
    compare_impact,
    measured_with,
    naive_projector,
    reliability,
    reliability_blended,
    season_impact,
    toi_prior_projector,
    walk_forward,
)
from nhl_model.breakeven import next_season
from nhl_model.calibration import interval_coverage, price_test
from nhl_model.calibration import report as calibration_report
from nhl_model.evaluate import corr as _eval_corr
from nhl_model.gar import (
    DEPTH_RANKS,
    Params,
    role_levels,
    season_gar,
    with_rapm,
    with_role_replacement,
)
from nhl_model.goalie_calibration import interval_coverage as goalie_interval_coverage
from nhl_model.goalie_calibration import price_test as goalie_price_test
from nhl_model.goalie_calibration import report as goalie_calibration_report
from nhl_model.pipeline import run as run_valuation
from nhl_model.pipeline import run_goalies
from nhl_model.repository import (
    build_season,
    complete_seasons_only,
    iter_rapm_games,
    last_eval,
    load_birth_dates,
    load_box,
    load_caps,
    load_contracts,
    load_gar,
    load_gar_params,
    load_goalie_ids,
    load_goalie_players,
    load_goalie_seasons,
    load_names,
    load_rapm,
    load_skater_facts,
    load_skater_seasons,
    load_stat_samples,
    load_valued_rows,
    save_accuracy,
    save_backtest,
    save_eval,
    save_features,
    save_forecast,
    save_gar,
    save_gar_build,
    save_goalie_test,
    save_next_contracts,
    save_rapm,
    save_values,
    season_progress,
)
from nhl_model.role import jobs_of
from nhl_model.valuation import Market
from nhl_model.version import model_version

# Earliest season with enough earlier ones to fit how projections age (data from 2008-09).
FIRST_AGING_TARGET = 20162017

# Defencemen Ville watches when the D price is compared (2026-12-10).
WATCH_D = (
    "E. Bouchard",
    "C. Makar",
    "Q. Hughes",
    "S. Gostisbehere",
    "A. Wilsby",
    "J. Chatfield",
    "D. Doughty",
)


def _compare_d_price(conn, args, caps, logics, progress, mults: list[float]) -> None:
    """Value the season with each D price multiplier and print, without saving."""
    gar, contracts = load_gar(conn), load_contracts(conn)
    births, stats = load_birth_dates(conn), load_stat_samples(conn)
    names = load_names(conn, sorted({c["player_id"] for c in contracts}))
    cap = caps[args.season][0]
    print("-- D price comparison (not saved; D price = shared price x multiplier)")
    for m in mults:
        r = run_valuation(
            gar,
            contracts,
            caps,
            args.season,
            births,
            logics,
            d_price_mult=m,
            relative_category=not args.interval_category,
            stat_samples=stats,
            progress=progress,
        )
        corr = {
            pos: _corr_or_nan(
                [
                    (float(v.value), float(c["cap_hit"]))
                    for c, p, v in r.valued
                    if p.position_group == pos and c["signing_status"] == "UFA"
                ]
            )
            for pos in ("F", "D")
        }
        # Correlation ignores the price level; the mean UFA surplus shows whether the
        # market pays a position more or less than the model's value.
        bias = {}
        for pos in ("F", "D"):
            su = [
                float(v.surplus)
                for c, p, v in r.valued
                if p.position_group == pos and c["signing_status"] == "UFA"
            ]
            bias[pos] = sum(su) / len(su) / 1e6 if su else float("nan")
        counts: dict[str, int] = {}
        for _, p, v in r.valued:
            if p.position_group == "D":
                counts[v.category] = counts.get(v.category, 0) + 1
        print(
            f"x{m}: D price {r.market.price_pct * m * cap:,.0f} $, F price "
            f"{r.market.price_pct * cap:,.0f} $; value vs UFA cap corr F {corr['F']:.3f} "
            f"D {corr['D']:.3f}; mean UFA surplus F {bias['F']:+.2f}M D {bias['D']:+.2f}M; "
            "D categories " + ", ".join(f"{k} {n}" for k, n in sorted(counts.items()))
        )
        for c, p, v in r.valued:
            name = names.get(c["player_id"], "")
            if p.position_group == "D" and name in WATCH_D:
                print(
                    f"    {name:<18} cap {float(c['cap_hit']) / 1e6:5.2f}M value "
                    f"{v.value / 1e6:5.2f}M surplus {v.surplus / 1e6:+6.2f}M {v.category}"
                )


def _corr_or_nan(pairs: list[tuple[float, float]]) -> float:
    c = _eval_corr(pairs)
    return float("nan") if c is None else c


def _git_sha() -> str | None:
    """GIT_SHA if set (CI/containers), else the checkout's HEAD when git is available."""
    if os.environ.get("GIT_SHA"):
        return os.environ["GIT_SHA"]
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5
        )
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def _run_eval(conn, season: int, params: dict, save: bool = True) -> None:
    """Score the saved valuation against the eval and the latest baseline run (the
    model as shipped), so a candidate is never judged against another candidate."""
    from nhl_model.evaluate import EYE_GATE_VIEW, EYE_REPORT_VIEWS, evaluate, report

    rows = load_valued_rows(conn, season)
    if not rows:
        print(f"-- eval: no saved valuation for {season}")
        return
    # The eye test gates on the site's default view when it is saved (Ville 2026-12-10);
    # the other views' hits are reported beside it.
    by_view = {v: load_valued_rows(conn, season, view=v) for v in EYE_REPORT_VIEWS}
    gate = next((v for v in (EYE_GATE_VIEW, "season") if by_view.get(v)), None)
    now = evaluate(rows, eye_rows=by_view[gate] if gate else None, eye_view=gate or "season")
    now["eye_hits_by_view"] = {
        v: evaluate(rows, eye_rows=r, eye_view=v)["eye_hits"] for v, r in by_view.items() if r
    }
    print(report(now, last_eval(conn, season, baseline=True)))
    if save:
        save_eval(conn, season, now, params, _git_sha())


def _goalie_study(conn, season: int, folder: Path | None, save_fade: Path | None) -> None:
    db, contracts, caps = load_goalie_seasons(conn), load_contracts(conn), load_caps(conn)
    if not db:
        print("no MoneyPuck goalie rows")
        return
    ids, progress = load_goalie_players(conn), season_progress(conn, season)
    # The price per goal as `value` fits it; no fallback price, so say which one was used.
    run = run_goalies(db, contracts, ids, caps, season, Market(0.0, 0.0, 0), progress)
    if folder is None:
        print("no --history: retired goalies' ages are missing, so older ages read too well")
    study = goalie_report.report(
        db,
        goalie_report.read_history(folder) if folder else ({}, {}, {}),
        load_birth_dates(conn),
        load_names(conn, sorted(ids)),
        run,
        contracts,
        ids,
        caps,
        season,
        progress,
    )
    if save_fade is not None:
        save_fade.write_text(goalie_list.dump_study(study), encoding="utf-8")
        print(f"fade saved to {save_fade}")


def _aging_fit(conn, folder: Path, save: Path | None) -> None:
    db = complete_seasons_only(conn, load_gar(conn))
    old, births = later_years.read_history(folder)
    gar = old | db  # the database wins where both have a season
    rows = later_years.later_seasons(gar, births | load_birth_dates(conn))
    newest = next_season(max(gar))
    targets = [s for s in [*sorted(gar), newest] if s >= FIRST_AGING_TARGET]
    curves = later_years.fit_before(rows, targets)
    if not all(curves[newest].values()):
        print("too few seasons to fit a curve, nothing saved")
        return
    print(f"{len(rows)} player seasons ahead of a projection, {min(gar)}-{max(gar)}")
    for pos, steps in curves[newest].items():
        print(f"{pos}: " + "  ".join(f"{a} {steps[a]:+.3f}" for a in range(20, 40, 2)))
    if save is not None:
        save.write_text(later_years.dump_curves(curves), encoding="utf-8")
        print(f"curves saved to {save}")


def _value_goalies(conn, args, caps, progress, r):
    """Goalie contracts (Ville 2026-12-09 round 3: GSAx by danger, strongly shrunk).
    The backtest decides whether they are saved; its result is saved either way."""
    seasons = load_goalie_seasons(conn)
    if not seasons:
        print("goalies: no MoneyPuck goalie rows, skipped")
        return None
    fallback = r.market_by_position["F"] if args.price_by_position else r.market
    g = run_goalies(
        seasons,
        load_contracts(conn),
        load_goalie_players(conn),
        caps,
        args.season,
        fallback,
        progress,
        relative_category=not args.interval_category,
    )
    t, cap = g.test, caps[args.season][0]
    print(
        f"goalies: backtest {t.better}/{len(t.seasons)} seasons closer than the league rate "
        f"(n={t.n}, prior x{t.k_mult}, grid {t.grid}) -> "
        + ("PASSED, saved" if t.passed else "not passed, goalie values NOT saved")
    )
    for sid, n, m, b in t.seasons:
        print(f"  {sid}: n={n:<3} SSE model {m:8.1f}  league rate {b:8.1f}")
    print(f"  range: save rate sigma {t.sigma}, workload sd {t.work_sd} xG faced")
    if g.workload:
        base, *past = g.workload.coef
        print(
            f"  workload, share of a team's xG: {base:.3f} + "
            + " + ".join(f"{c:.3f} x {n}" for c, n in zip(past, ("last", "-2", "-3"), strict=True))
        )
    else:
        print("  workload: too few seasons to fit, plain average of past seasons")
    print(
        "  prior K (xG faced): "
        + ", ".join(f"{d} {k:.0f}" for d, k in g.shrinkage.k.items())
        + "; replacement GSAx/xG: "
        + ", ".join(f"{d} {x:+.3f}" for d, x in g.shrinkage.replacement.items())
    )
    print(
        f"  price per goal ({g.market_source}, n={g.market.n}): "
        f"{g.market.price_pct * cap:,.0f} $; valued {len(g.valued)}, "
        f"skipped {g.skipped} with no MoneyPuck season"
    )
    counts: dict[str, int] = {}
    for _, _, v in g.contract_view:
        counts[v.category] = counts.get(v.category, 0) + 1
    print(f"  whole-contract categories: {dict(sorted(counts.items()))}")
    for c, p, v in (
        sorted(g.valued, key=lambda x: -x[2].surplus)[:5]
        + sorted(g.valued, key=lambda x: x[2].surplus)[:5]
    ):
        print(
            f"  {c['player_id']} cap {float(c['cap_hit']):>11,.0f} value {v.value:>11,.0f} "
            f"GAR {p.gar:5.1f} ({p.gar_low:.1f}..{p.gar_high:.1f}) {v.category}"
        )
    save_goalie_test(
        conn,
        args.season,
        t,
        {
            "seasons": t.seasons,
            "grid": {str(k): v for k, v in t.grid.items()},
            "k": g.shrinkage.k,
            "work_sd": t.work_sd,
            "mean": g.shrinkage.mean,
            "replacement": g.shrinkage.replacement,
            "market_source": g.market_source,
            "price_pct": g.market.price_pct,
            "n_market": g.market.n,
            "n_valued": len(g.valued),
        },
    )
    return g


def _save_accuracy(conn, season: int, r, use_job: bool, goalies_shown: bool) -> None:
    """The "How accurate is the model?" page (Ville, 2026-12-25): the likely contract's test
    deal by deal, and how often the ranges held in past seasons."""
    gar = complete_seasons_only(conn, load_gar(conn))
    jobs = jobs_of(load_skater_facts(conn).box) if use_job else None
    market_d = r.market_by_position.get("D") if use_job else None
    ranges = {"skater": interval_coverage(gar, jobs, market_d).shown_by_season}
    if goalies_shown:
        goalies = complete_seasons_only(conn, load_goalie_seasons(conn))
        ranges["goalie"] = goalie_interval_coverage(goalies).shown_by_season
    n = save_accuracy(conn, season, r.next_walk, ranges)
    print(
        f"accuracy page: {n} tested deals, ranges tested on "
        + ", ".join(f"{len(by)} {kind} seasons" for kind, by in ranges.items())
    )


def _goalie_next(conn, season: int, caps, progress) -> goalie_list.GoalieList | None:
    """Goalies for the upcoming free agents list (Ville, 2026-12-22)."""
    study = goalie_list.load_study()
    if study is None:
        print("goalie next contracts: no goalie_fade.json, skipped")
        return None
    ids = load_goalie_players(conn)
    got = goalie_list.goalie_next_contracts(
        load_goalie_seasons(conn),
        [c for c in load_contracts(conn) if c["player_id"] in ids],
        load_birth_dates(conn),
        caps,
        season,
        progress,
        study,
    )
    print(f"goalie next contracts (fade fitted through {study.last_season}):")
    goalie_report.print_deal_test(got, caps[season][0])
    return got


def _report_next_contracts(conn, season: int, r, goalies: goalie_list.GoalieList | None) -> None:
    """Save and print the upcoming RFA/UFA predictions and their Q7 test."""
    n = save_next_contracts(conn, season, r.next_contracts, r.next_test, goalies, r.next_walk)
    t = r.next_test
    n_g = len(goalies.rows) if goalies else 0
    ext = sum(1 for x in r.next_contracts if x.extension)
    print(f"next contracts: {n - n_g} expiring skaters ({ext} already extended), {n_g} goalies")
    if t is not None:
        print(
            f"  likely-contract test (leave one out, n={t.n}): comparables MAE "
            f"{t.mae_comparables:.2%} of the cap vs market fit {t.mae_market:.2%} "
            f"-> {'PASSED' if t.passed else 'not passed (Lab only)'}"
        )
        print(
            f"  likely term error: plain match {t.mae_term:.2f} y, age-weighted "
            f"{t.mae_term_age:.2f} y -> {'age-weighted' if t.term_by_age else 'plain'} in use"
        )
        for g, (k, a, b) in sorted(t.by_group.items()):
            print(f"    {g:<6} n={k:<4} comparables {a:.2%}  market {b:.2%}")
    if w := r.next_walk:
        print(
            f"  second version, deals predicted from earlier ones only (n={w.n}): error "
            f"{w.mae / 1e6:.2f} M$ vs {w.mae_first / 1e6:.2f} M$ for the first version "
            f"({w.mae_known_term / 1e6:.2f} M$ given the real length), bias {w.bias / 1e6:+.2f} M$, "
            f"length off by {w.mae_term:.1f} y -> {'in use' if w.passed else 'not in use'}"
        )
        done = [x for x in r.next_contracts if x.extension and x.likely]
        if done:
            miss = [x.likely.aav - x.extension.cap_hit for x in done]
            print(
                f"  against {len(done)} signed extensions: error "
                f"{sum(map(abs, miss)) / len(miss) / 1e6:.2f} M$, bias {sum(miss) / len(miss) / 1e6:+.2f} M$"
            )
    names = load_names(conn, [x.player_id for x in r.next_contracts])
    stars = [x for x in r.next_contracts if x.deserved.star > 0]
    if stars:
        print(
            "  star premium in Deserved: "
            + ", ".join(
                f"{names.get(x.player_id, x.player_id)} {x.deserved.star / 1e6:+.1f} M$"
                for x in sorted(stars, key=lambda x: -x.deserved.star)
            )
        )
    top = sorted(r.next_contracts, key=lambda x: -x.deserved.aav)[:10]
    for x in top:
        lk = f"likely {x.likely.aav / 1e6:5.2f} M$ x {x.likely.term}" if x.likely else "likely -"
        print(
            f"  {names.get(x.player_id, x.player_id):<20} {x.status} deserved "
            f"{x.deserved.aav / 1e6:5.2f} M$ x {x.deserved.best_term}  {lk}"
        )


def season_range(first: int, last: int) -> list[int]:
    return [y * 10000 + y + 1 for y in range(first // 10000, last // 10000 + 1)]


def _run_rapm(conn, seasons: list[int], lam: float | None) -> None:
    """Fit and save 5v5 RAPM per season; print the data checks."""
    goalies = load_goalie_ids(conn)
    for season_id in seasons:
        stints: list[rapm.Stint] = []
        diag = rapm.GameDiagnostics()
        games = no_stints = no_shots = 0
        for game in iter_rapm_games(conn, season_id):
            s, d = rapm.build_stints(game, goalies)
            if not s:
                no_stints += 1
                continue
            if not game.shots:
                no_shots += 1  # stints without xG would pull the rates down
                continue
            stints += s
            diag.add(d)
            games += 1
        if not stints:
            print(f"rapm {season_id}: no games with shift data, skipped")
            continue
        fit = rapm.fit(rapm.design(stints), lam)
        shots = diag.shots_5v5 + diag.shots_unmatched
        unmatched = diag.shots_unmatched / shots if shots else 0.0
        goal_match = diag.goals_matched / diag.goals if diag.goals else 0.0
        hours = diag.seconds_5v5 / 3600 / games
        print(
            f"rapm {season_id}: {games} games, {hours:.1f} h of 5v5 per game, "
            f"{diag.shots_5v5} shots ({unmatched:.1%} unmatched), "
            f"goals matched to play-by-play {goal_match:.1%}, lambda {fit.lam:g}, "
            f"{len(fit.xgf60)} players; left out: {no_stints} games without 5v5 stints, "
            f"{no_shots} without MoneyPuck shots"
        )
        if fit.cv_error and fit.lam in (min(fit.cv_error), max(fit.cv_error)):
            print("  WARNING: lambda is at the edge of the grid; the CV choice is uncertain")
        # checks on the data join: MoneyPuck time vs NHL times, and 5v5 per game
        if goal_match < 0.9 or unmatched > 0.1 or not 0.6 < hours < 1.0:
            print("  WARNING: the shot/shift join looks wrong; check before using this season")
        print("  covariates: " + ", ".join(f"{k} {v:+.3f}" for k, v in fit.covariates.items()))
        save_rapm(
            conn,
            season_id,
            fit,
            games,
            {
                **{k: v for k, v in vars(diag).items()},
                "games_no_stints": no_stints,
                "games_no_shots": no_shots,
                "intercept": fit.intercept,
                "covariates": fit.covariates,
                "cv_error": {str(k): v for k, v in fit.cv_error.items()},
            },
        )


def _impact_rapm(conn, gar, raw, impact, base) -> None:
    """rapm_ev candidate (Ville 2026-12-10): the impact test for all skaters, F and D."""
    season_rapm = load_rapm(conn)
    if not season_rapm:
        print("rapm_ev: no RAPM rows (run nhl-model rapm), skipped")
        return
    missing = [sid for sid in raw if sid not in season_rapm]
    if missing:
        print(f"rapm_ev: no RAPM for seasons {missing}; they keep on/off")
    params = Params(rapm_ev=True)
    alt = {
        sid: season_gar(with_rapm(rows, season_rapm.get(sid, {})), params)
        for sid, rows in raw.items()
    }
    cand = measured_with(alt, walk_forward)
    avg = lambda v: sum(v) / len(v) if v else float("nan")  # noqa: E731
    for label, pos in (("all", None), ("F", "F"), ("D", "D")):
        sub = (
            gar
            if pos is None
            else {s: [r for r in rows if r.position_group == pos] for s, rows in gar.items()}
        )
        res = compare_impact(base, cand, sub, impact)
        cs = [c for _, c in res.seasons.values() if c is not None]
        bs = [b for b, _ in res.seasons.values() if b is not None]
        print(
            f"{'rapm_ev ' + label:<34} corr {avg(cs):.3f} vs {avg(bs):.3f}  "
            f"wins {res.wins}/{len(res.seasons)}  passed={res.passed}"
        )
        suffix = "" if pos is None else f",{pos}"
        save_backtest(
            conn, "rapm_ev", f"reliability_shrinkage(impact{suffix})", res, asdict(params)
        )


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser(prog="nhl-model")
    sub = parser.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("features", help="Build weighted 3-season features per target season")
    f.add_argument("--from-season", type=int, default=20182019)
    f.add_argument("--to-season", type=int, required=True)
    g = sub.add_parser("gar", help="Goals Above Replacement per skater season (MoneyPuck)")
    g.add_argument("--from-season", type=int, default=20152016)
    g.add_argument("--to-season", type=int, required=True)
    # Unset = the model default in Params (individual offence is on since 2026-12-10).
    g.add_argument("--credit-per-ixg", type=float, default=None, help="individual offence")
    g.add_argument("--goals-per-a1", type=float, default=None, help="per primary assist")
    g.add_argument("--hd-extra", type=float, default=None, help="defence: high-danger xGA")
    g.add_argument("--goals-per-block", type=float, default=None, help="defence: blocks")
    g.add_argument("--goals-per-dz-start", type=float, default=None, help="defence: DZ starts")
    g.add_argument(
        "--d-offence-floor",
        action="store_const",
        const=True,
        default=None,
        help="candidate: a defenceman's shooting and playmaking only add",
    )
    g.add_argument(
        "--rapm-ev",
        action="store_const",
        const=True,
        default=None,
        help="candidate: ev_offense/ev_defense from 5v5 RAPM (run nhl-model rapm first)",
    )
    rp = sub.add_parser("rapm", help="5v5 RAPM per season from shift charts and MoneyPuck shots")
    rp.add_argument("--from-season", type=int, default=20152016)
    rp.add_argument("--to-season", type=int, required=True)
    rp.add_argument("--lambda", dest="lam", type=float, help="fixed ridge penalty (default: CV)")
    sub.add_parser("backtest", help="Reliability-shrunk projection vs naive, 2018-19..2025-26")
    sub.add_parser(
        "backtest-impact",
        help="GAR definitions (individual offence grid) vs next season's actual on-ice impact",
    )
    gst = sub.add_parser(
        "goalie-study",
        help="Goalies by age, swing, data needed and next contracts (prints; never writes the database)",
    )
    gst.add_argument("--season", type=int, default=20262027)
    gst.add_argument("--history", type=Path, help="folder with mp_goalies_YYYY.csv and births.csv")
    gst.add_argument(
        "--save-fade",
        type=Path,
        help="write the fitted fade to this file (goalie_fade.json, used by `value`)",
    )
    af = sub.add_parser(
        "aging-fit",
        help="How a projection ages over later contract years (prints; never writes the database)",
    )
    af.add_argument(
        "--history",
        type=Path,
        required=True,
        help="folder with mp_skaters_YYYY.csv (2008-2014) and players_lookup.csv",
    )
    af.add_argument(
        "--save", type=Path, help="write the curves to this file (later_years.json, for `value`)"
    )
    sub.add_parser(
        "calibrate",
        help="Do the 90 %% ranges hold, and how close are prices for deals not seen (read-only)",
    )
    ev = sub.add_parser("eval", help="Score the saved valuation: eye test, correlations")
    ev.add_argument("--season", type=int, default=20262027)
    ev.add_argument(
        "--save", action="store_true", help="also save (value runs save their own eval)"
    )
    v = sub.add_parser("value", help="Price per goal and every contract's value for a season")
    v.add_argument("--season", type=int, default=20262027)
    v.add_argument(
        "--with",
        dest="with_logic",
        default="",
        help="accepted optional logics, comma-separated: aging_curve,aging_33plus,trend,old_toi_pace,role_replacement,season_noise,position_base",
    )
    # Ville 2026-12-10: forwards and defencemen get their own market price per goal (D
    # about 1.9x F). --shared-price brings back the one price of before (with
    # --d-price-mult, which only applies to the shared price).
    v.add_argument(
        "--price-by-position",
        dest="price_by_position",
        action="store_true",
        help="price per goal fitted for F and D apart (the default)",
    )
    v.add_argument(
        "--shared-price",
        dest="price_by_position",
        action="store_false",
        help="one price per goal for F and D (before 2026-12-10)",
    )
    v.set_defaults(price_by_position=True)
    v.add_argument(
        "--gar-only",
        dest="price_job",
        action="store_false",
        help="price defencemen on GAR alone, without their minutes (before 2026-12-25)",
    )
    v.add_argument(
        "--d-price-mult",
        type=float,
        default=1.0,
        help="candidate: one price, a defenceman's GAR counts this many times",
    )
    v.add_argument(
        "--compare-d-price",
        default="",
        help="with --shared-price: also print (not save) results for these D price "
        "multipliers, e.g. 1.4,1.9 (x the shared price)",
    )
    v.add_argument(
        "--interval-category",
        action="store_true",
        help="old rule: category from the 50 %% interval (default is position-relative)",
    )
    gf = sub.add_parser(
        "game-fit", help="Fit the game model on past seasons from CSV exports (once a year)"
    )
    gf.add_argument("--export", type=Path, required=True, help="folder with the .csv.gz files")
    gf.add_argument("--through", type=int, required=True, help="last season to fit on")
    gf.add_argument("--save", type=Path, help="write the fitted model to this file")
    bf = sub.add_parser(
        "bet-fit", help="Fit and test the bet models on past seasons (same exports as game-fit)"
    )
    bf.add_argument("--export", type=Path, required=True, help="folder with the .csv.gz files")
    bf.add_argument("--through", type=int, required=True, help="last season to fit on")
    bf.add_argument("--save", type=Path, help="write the fitted model to this file")
    gm = sub.add_parser("game-forecast", help="Win probabilities of the coming week's games")
    gm.add_argument("--season", type=int, required=True)
    pt = sub.add_parser("playoff-test", help="Test the playoff chances on past seasons (exports)")
    pt.add_argument("--export", type=Path, required=True, help="folder with the CSV exports")
    args = parser.parse_args(argv)
    if args.cmd == "playoff-test":
        playoff_test.run(args.export)
        return 0
    if args.cmd == "bet-fit":
        print("\n".join(bet_fit.run(args.export, args.through, args.save)))
        return 0
    if args.cmd == "game-fit":
        print("\n".join(game_fit.run(args.export, args.through, args.save)))
        return 0
    if getattr(args, "d_price_mult", 1.0) <= 0:
        parser.error("--d-price-mult must be positive")
    if getattr(args, "d_price_mult", 1.0) != 1.0 and getattr(args, "price_by_position", False):
        parser.error("--d-price-mult applies to the shared price: add --shared-price")
    if "position_base" in getattr(args, "with_logic", "") and not getattr(
        args, "price_by_position", True
    ):
        parser.error("position_base needs the per-position price: drop --shared-price")
    if getattr(args, "compare_d_price", "") and getattr(args, "price_by_position", False):
        parser.error("--compare-d-price applies to the shared price: add --shared-price")

    with connect(get_settings().database_url) as conn:
        if args.cmd == "features":
            for season_id in season_range(args.from_season, args.to_season):
                n = save_features(conn, build_season(conn, season_id))
                logging.info("features %s: %d players", season_id, n)
        elif args.cmd == "game-forecast":
            now = game_forecast.season_state(conn, args.season)
            print(game_forecast.run(conn, args.season, now=now))
            print(season_outlook.run(conn, now))
        elif args.cmd == "gar":
            for season_id in season_range(args.from_season, args.to_season):
                chosen = {
                    "credit_per_ixg": args.credit_per_ixg,
                    "goals_per_primary_assist": args.goals_per_a1,
                    "hd_extra": args.hd_extra,
                    "goals_per_block": args.goals_per_block,
                    "goals_per_dz_start": args.goals_per_dz_start,
                    "d_offence_floor": args.d_offence_floor,
                    "rapm_ev": args.rapm_ev,
                }
                params = Params(**{k: v for k, v in chosen.items() if v is not None})
                rows = load_skater_seasons(conn, season_id)
                if params.rapm_ev:
                    season_rapm = load_rapm(conn).get(season_id, {})
                    if not season_rapm:
                        logging.warning("gar %s: no RAPM rows, on/off used", season_id)
                    rows = with_rapm(rows, season_rapm)
                n = save_gar(conn, season_gar(rows, params))
                default = asdict(Params())
                save_gar_build(
                    conn, season_id, {k: v for k, v in asdict(params).items() if v != default[k]}
                )
                logging.info("gar %s: %d skaters", season_id, n)
        elif args.cmd == "rapm":
            _run_rapm(conn, season_range(args.from_season, args.to_season), args.lam)
        elif args.cmd == "backtest":
            gar = complete_seasons_only(conn, load_gar(conn))
            # Walk-forward (card 0001): each target season is projected with a fit on the
            # seasons before it. The all-season weights are printed for reference only.
            shrunk = walk_forward(gar)
            result = compare(naive_projector, shrunk, gar)
            for (pos, comp), w in sorted(reliability(gar).weight.items()):
                print(f"reliability {pos} {comp:<13} {w:.2f}")
            for t, (b, c) in sorted(result.seasons.items()):
                fmt = lambda v: "   -  " if v is None else f"{v:6.3f}"  # noqa: E731
                print(f"{t}  naive {fmt(b)}  shrunk {fmt(c)}")
            print(f"wins {result.wins}/{len(result.seasons)}  passed={result.passed}")
            save_backtest(conn, "reliability_shrinkage", "naive", result, asdict(Params()))
            births = load_birth_dates(conn)
            for name, candidate in candidates(shrunk, gar, births).items():
                res = compare(shrunk, candidate, gar)
                print(f"-- {name} vs reliability_shrinkage")
                for t, (b, c) in sorted(res.seasons.items()):
                    fmt = lambda v: "   -  " if v is None else f"{v:6.3f}"  # noqa: E731
                    print(f"{t}  base {fmt(b)}  {name} {fmt(c)}")
                print(f"wins {res.wins}/{len(res.seasons)}  passed={res.passed}")
                save_backtest(conn, name, "reliability_shrinkage", res, {})
            more = {
                "toi_prior": walk_forward(gar, make=lambda rel: toi_prior_projector(rel, gar)),
                "reliability_3yr": walk_forward(gar, fit=reliability_blended),
            }
            merits = Params(hd_extra=0.5, goals_per_block=0.02, goals_per_dz_start=0.01)
            alt = {sid: season_gar(load_skater_seasons(conn, sid), merits) for sid in sorted(gar)}
            more["defence_merits"] = measured_with(alt, walk_forward)
            for name, candidate in more.items():
                res = compare(shrunk, candidate, gar)
                print(f"-- {name} vs reliability_shrinkage")
                for pos in ("F", "D"):
                    sub = {
                        sid: [r for r in rows if r.position_group == pos]
                        for sid, rows in gar.items()
                    }
                    rp = compare(shrunk, candidate, sub)
                    print(f"   {pos}: wins {rp.wins}/{len(rp.seasons)}")
                for t, (b, c) in sorted(res.seasons.items()):
                    fmt = lambda v: "   -  " if v is None else f"{v:6.3f}"  # noqa: E731
                    print(f"{t}  base {fmt(b)}  {name} {fmt(c)}")
                print(f"wins {res.wins}/{len(res.seasons)}  passed={res.passed}")
                params = asdict(merits) if name == "defence_merits" else {}
                save_backtest(conn, name, "reliability_shrinkage", res, params)
        elif args.cmd == "backtest-impact":
            gar = complete_seasons_only(conn, load_gar(conn))
            raw = {sid: load_skater_seasons(conn, sid) for sid in sorted(gar)}
            impact = {sid: season_impact(rows) for sid, rows in raw.items()}
            base = walk_forward(gar)
            r3 = compare_impact(base, walk_forward(gar, fit=reliability_blended), gar, impact)
            print(f"reliability_3yr  wins {r3.wins}/{len(r3.seasons)}  passed={r3.passed}")
            save_backtest(conn, "reliability_3yr", "reliability_shrinkage(impact)", r3, {})
            grid = [(x, a) for x in (0.0, 0.25, 0.5, 0.8) for a in (0.0, 0.25, 0.5) if x or a]
            base_res = compare_impact(base, base, gar, impact)
            print("baseline correlation by season:")
            for t, (b, _) in sorted(base_res.seasons.items()):
                print(f"  {t}  {'-' if b is None else f'{b:.3f}'}")
            for x, a in grid:
                params = Params(credit_per_ixg=x, goals_per_primary_assist=a)
                alt = {sid: season_gar(rows, params) for sid, rows in raw.items()}
                cand = measured_with(alt, walk_forward)
                res = compare_impact(base, cand, gar, impact)
                cs = [c for _, c in res.seasons.values() if c is not None]
                bs = [b for b, _ in res.seasons.values() if b is not None]
                mean = lambda v: sum(v) / len(v) if v else float("nan")  # noqa: E731
                name = f"offence ixg={x} a1={a}"
                print(
                    f"{name:<28} corr {mean(cs):.3f} vs {mean(bs):.3f}  "
                    f"wins {res.wins}/{len(res.seasons)}  passed={res.passed}"
                )
                save_backtest(conn, name, "reliability_shrinkage(impact)", res, asdict(params))
            # Q6 (Ville 2026-12-10): role-based replacement level, the same impact test.
            mean = lambda v: sum(v) / len(v) if v else float("nan")  # noqa: E731
            alt = {sid: with_role_replacement(rows, role_levels(rows)) for sid, rows in gar.items()}
            cand = measured_with(alt, walk_forward)
            res = compare_impact(base, cand, gar, impact)
            cs = [c for _, c in res.seasons.values() if c is not None]
            bs = [b for b, _ in res.seasons.values() if b is not None]
            print(
                f"{'role_replacement':<28} corr {mean(cs):.3f} vs {mean(bs):.3f}  "
                f"wins {res.wins}/{len(res.seasons)}  passed={res.passed}"
            )
            save_backtest(
                conn,
                "role_replacement",
                "reliability_shrinkage(impact)",
                res,
                {"depth_ranks": DEPTH_RANKS},
            )
            # B (Ville 2026-12-10): defence merits, judged on defencemen's actual impact.
            d_gar = {s: [r for r in rows if r.position_group == "D"] for s, rows in gar.items()}
            d_base = compare_impact(base, base, d_gar, impact)
            bs = [b for b, _ in d_base.seasons.values() if b is not None]
            avg = lambda v: sum(v) / len(v) if v else float("nan")  # noqa: E731
            print(f"defence baseline (D only) corr {avg(bs):.3f}")
            for hd, blk, dz in (
                (0.5, 0.0, 0.0),
                (0.0, 0.02, 0.0),
                (0.0, 0.0, 0.01),
                (0.5, 0.02, 0.01),
                (1.0, 0.02, 0.01),
            ):
                params = Params(hd_extra=hd, goals_per_block=blk, goals_per_dz_start=dz)
                alt = {sid: season_gar(rows, params) for sid, rows in raw.items()}
                cand = measured_with(alt, walk_forward)
                res = compare_impact(base, cand, d_gar, impact)
                cs = [c for _, c in res.seasons.values() if c is not None]
                name = f"defence hd={hd} blk={blk} dz={dz}"
                print(
                    f"{name:<34} D corr {avg(cs):.3f} vs {avg(bs):.3f}  "
                    f"wins {res.wins}/{len(res.seasons)}  passed={res.passed}"
                )
                save_backtest(conn, name, "reliability_shrinkage(impact,D)", res, asdict(params))
            # Q1 (Ville 2026-12-10): a defenceman's shooting and playmaking only add.
            params = Params(d_offence_floor=True)
            alt = {sid: season_gar(rows, params) for sid, rows in raw.items()}
            cand = measured_with(alt, walk_forward)
            res = compare_impact(base, cand, d_gar, impact)
            cs = [c for _, c in res.seasons.values() if c is not None]
            print(
                f"{'d_offence_floor':<34} D corr {avg(cs):.3f} vs {avg(bs):.3f}  "
                f"wins {res.wins}/{len(res.seasons)}  passed={res.passed}"
            )
            save_backtest(
                conn, "d_offence_floor", "reliability_shrinkage(impact,D)", res, asdict(params)
            )
            _impact_rapm(conn, gar, raw, impact, base)
        elif args.cmd == "goalie-study":
            conn.execute("SET default_transaction_read_only = on")
            conn.commit()
            _goalie_study(conn, args.season, args.history, args.save_fade)
        elif args.cmd == "aging-fit":
            conn.read_only = True  # the database refuses any write from here on
            _aging_fit(conn, args.history, args.save)
        elif args.cmd == "calibrate":
            conn.read_only = True  # the database refuses any write from here on
            rows, caps = load_gar(conn), load_caps(conn)
            gar = complete_seasons_only(conn, rows)
            contracts = load_contracts(conn)
            facts, newest = load_skater_facts(conn), max(gar, default=0)
            jobs = jobs_of(facts.box)
            prices = price_test(gar, contracts, caps, jobs)
            # What a defenceman's minutes pay against his GAR, fitted as `value` does.
            market_d = None
            if newest in caps:
                fitted = run_valuation(
                    gar, contracts, caps, newest, price_by_position=True, facts=facts
                )
                market_d = fitted.market_by_position["D"]
            # Dollars at the cap of the newest season with rows; caps also holds later ones.
            cap = caps.get(max(rows, default=0))
            cap = cap[0] if cap else None
            print(
                calibration_report(
                    interval_coverage(gar, jobs, market_d),
                    prices,
                    cap,
                    price_test(gar, contracts, caps),
                )
            )
            goalies = complete_seasons_only(conn, load_goalie_seasons(conn))
            goalie_prices = goalie_price_test(goalies, contracts, load_goalie_players(conn), caps)
            print(goalie_calibration_report(goalie_interval_coverage(goalies), goalie_prices, cap))
        elif args.cmd == "eval":
            _run_eval(conn, args.season, {"source": "eval"}, save=args.save)
        elif args.cmd == "value":
            caps = load_caps(conn)
            logics = frozenset(x for x in args.with_logic.split(",") if x)
            progress = season_progress(conn, args.season)
            if progress is not None and progress < 1:
                print(f"season {args.season} under way: {progress:.0%} of games played")
            r = run_valuation(
                load_gar(conn),
                load_contracts(conn),
                caps,
                args.season,
                load_birth_dates(conn),
                logics,
                price_by_position=args.price_by_position,
                d_price_mult=args.d_price_mult,
                relative_category=not args.interval_category,
                stat_samples=load_stat_samples(conn),
                progress=progress,
                box=load_box(conn),
                facts=load_skater_facts(conn),
                price_job=args.price_job,
                later_curve=later_years.curve_for(args.season, later_years.load_curves()),
            )
            n_now = sum(1 for _, p, _ in r.valued if p.realized_gar is not None)
            print(f"valued with this season so far: {n_now} contracts")
            print(f"'This season' view: {len(r.season_view)} contracts (rest too early)")
            if r.rate_noise:
                noise = {k: round(v, 3) for k, v in r.rate_noise.items()}
                print(f"season_noise: sd of a one-hour GAR rate by position {noise}")
            print(f"'Contract so far' view: {len(r.to_date_view)} contracts (rest new this season)")
            print(f"'Whole contract' view: {len(r.contract_view)} contracts")
            print(f"logics: {', '.join(sorted(logics)) or 'none'}")
            g = _value_goalies(conn, args, caps, progress, r)
            shown = g if g is not None and g.test.passed else None
            n = save_values(
                conn,
                args.season,
                r.market,
                r.sigma_per60,
                r.valued + (shown.valued if shown else []),
                r.breakeven,
                progress,
                r.season_view + (shown.season_view if shown else []),
                r.to_date_view + (shown.to_date_view if shown else []),
                r.contract_view + (shown.contract_view if shown else []),
            )
            cap = caps[args.season][0]
            print(f"market fit on {r.market.n} UFA/RFA contracts")
            # model.market_fit keeps the shared fit (for reference); with the default
            # per-position prices the F and D lines below are the ones in use.
            label = "shared, reference only" if args.price_by_position else "UFA"
            print(f"price per goal ({label}): {r.market.price_pct * cap:,.0f} $")
            if args.d_price_mult != 1.0:
                d_price = r.market.price_pct * args.d_price_mult * cap
                print(f"  D price per goal (x{args.d_price_mult}): {d_price:,.0f} $")
            print(f"RFA saving: {-r.market.rfa_discount_pct * cap:,.0f} $")
            if r.market_with_youth:
                y = r.market_with_youth
                print(
                    f"with youth term: price {y.price_pct * cap:,.0f} $, "
                    f"RFA saving {-y.rfa_discount_pct * cap:,.0f} $, "
                    f"per year under 26 {y.youth_pct * cap:,.0f} $"
                )
            for pos, sg in r.sigma_by_position.items():
                print(f"  {pos}: projection sigma {sg:.3f} GAR/60")
            for pos, m in r.market_by_position.items():
                base = f", base {m.base_pct * cap:,.0f} $" if m.base_pct else ""
                print(f"  {pos}: price per goal {m.price_pct * cap:,.0f} ${base} (n={m.n})")
                if m.ev_pct or m.sh_pct:
                    print(
                        f"     and per hour beyond a fringe role {m.ev_pct * cap:,.0f} $, "
                        f"per hour short-handed {m.sh_pct * cap:,.0f} $"
                    )
            counts: dict[tuple[str, str], int] = {}
            for _, p, val in r.valued:
                key = (p.position_group, val.category)
                counts[key] = counts.get(key, 0) + 1
            for (pos, cat), k in sorted(counts.items()):
                print(f"  {pos} {cat:<10} {k}")
            print(f"projection sigma: {r.sigma_per60:.3f} GAR/60")
            for pos in ("F", "D"):
                ufa = [
                    (float(val.value), float(c["cap_hit"]))
                    for c, p, val in r.valued
                    if p.position_group == pos and c["signing_status"] == "UFA"
                ]
                print(f"  {pos}: value vs UFA cap hit corr {_corr_or_nan(ufa):.3f} (n={len(ufa)})")
            n_g = len(shown.valued) if shown else 0
            n_gc = len(g.valued) + g.skipped if g else 0  # goalie contracts in force
            print(
                f"valued {n} contracts ({n_g} goalies), skipped {r.skipped - n_gc} skaters "
                f"without NHL history" + (f" and {n_gc - n_g} goalies" if n_gc - n_g else "")
            )
            # Goalies are listed only while the goalie projection passes its backtest.
            gn = _goalie_next(conn, args.season, caps, progress) if shown else None
            _report_next_contracts(conn, args.season, r, gn)
            use_job = args.price_job and args.price_by_position
            params = {
                "d_price_mult": args.d_price_mult,
                "logics": sorted(logics),
                "price_by_position": args.price_by_position,
                "price_job": use_job,
                "gar_params": load_gar_params(conn),
            }
            markets = (
                dict(r.market_by_position)
                if args.price_by_position
                else {
                    "F": r.market,
                    "D": replace(r.market, price_pct=r.market.price_pct * args.d_price_mult),
                }
            )
            if shown:
                markets["G"] = shown.market
            run_id, n_kept, n_next = save_forecast(
                conn,
                args.season,
                params
                | {
                    "interval_category": args.interval_category,
                    "model_version": model_version(),
                },
                _git_sha(),
                progress,
                cap,
                markets,
            )
            print(f"forecast history: run {run_id}, {n_kept} contracts, {n_next} next contracts")
            _run_eval(conn, args.season, params)
            # Last of the saved results: display only, so a failure here costs nothing else.
            _save_accuracy(conn, args.season, r, use_job, shown is not None)
            mults = [float(x) for x in args.compare_d_price.split(",") if x.strip()]
            if mults:
                _compare_d_price(conn, args, caps, logics, progress, mults)
            ranked = sorted(r.valued, key=lambda x: x[2].surplus)
            for label, part in (("best", reversed(ranked[-5:])), ("worst", ranked[:5])):
                for c, p, val in part:
                    print(
                        f"{label:5} {c['player_id']} cap {c['cap_hit']:>11,.0f} "
                        f"value {val.value:>11,.0f} surplus {val.surplus:>12,.0f} "
                        f"GAR {p.gar:5.1f} {val.category}"
                    )
                    b = r.breakeven.get(c["contract_id"])
                    if b and b.years:
                        y0 = b.years[0]
                        print(
                            f"      break-even {y0.breakeven_gar:.1f} GAR "
                            f"(~{y0.required.get('points', '?')} pts), expected "
                            f"{y0.expected_gar:.1f}; pays back {b.payback_season}; "
                            + (
                                f"comparables made it {b.success_pct}% (n={b.n_comparables})"
                                if b.success_pct is not None
                                else f"too few comparables (n={b.n_comparables})"
                            )
                        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
