"""Database reads and writes for the model."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping

import psycopg
from psycopg.types.json import Jsonb

from nhl_model.backtest import Comparison
from nhl_model.breakeven import BreakEven, StatSample
from nhl_model.calibration import Coverage
from nhl_model.evaluate import ValuedRow
from nhl_model.features import (
    RATE_FEATURES,
    FeatureRow,
    SeasonRow,
    build_features,
    position_group,
    previous_seasons,
)
from nhl_model.gar import COMPONENTS, GarRow, SituationRow, SkaterSeason
from nhl_model.goalie_list import GoalieList
from nhl_model.goalies import DANGERS, GoalieSeason, GoalieTest
from nhl_model.next_contract import SHOWN, Likely, LooTest, NextContract, Offer
from nhl_model.rapm import EventIn, GameIn, ShiftIn, ShotIn
from nhl_model.skater_next import Line, SkaterFacts, WalkForward
from nhl_model.valuation import Z90, Market, Projection, ToDate, Valuation, WholeContract


def load_history(conn: psycopg.Connection, season_id: int) -> dict[int, list[SeasonRow]]:
    """Regular-season rows for the three seasons before season_id, per player."""
    cols = ", ".join(RATE_FEATURES)
    rows = conn.execute(
        f"""
        SELECT player_id, season_id, games_played, {cols}
          FROM core.v_skater_season_rates
         WHERE season_id = ANY(%s)
        """,
        (previous_seasons(season_id),),
    ).fetchall()
    out: dict[int, list[SeasonRow]] = defaultdict(list)
    for r in rows:
        out[r["player_id"]].append(
            SeasonRow(
                season_id=r["season_id"],
                games_played=r["games_played"] or 0,
                values={k: (float(r[k]) if r[k] is not None else None) for k in RATE_FEATURES},
            )
        )
    return out


def load_players(conn: psycopg.Connection, player_ids: list[int]) -> dict[int, dict]:
    """Birth date and position: registry first, else the latest NHL season report."""
    rows = conn.execute(
        """
        SELECT s.player_id,
               p.birth_date,
               COALESCE(p.position, latest.position) AS position
          FROM unnest(%s::int[]) AS s(player_id)
          LEFT JOIN core.player p USING (player_id)
          LEFT JOIN LATERAL (
                SELECT position FROM core.nhl_skater_season n
                 WHERE n.player_id = s.player_id ORDER BY season_id DESC LIMIT 1) latest ON true
        """,
        (player_ids,),
    ).fetchall()
    return {r["player_id"]: r for r in rows}


def load_names(conn: psycopg.Connection, player_ids: list[int]) -> dict[int, str]:
    """player -> "F. Lastname", for printed reports."""
    rows = conn.execute(
        "SELECT player_id, first_name, last_name FROM core.player WHERE player_id = ANY(%s)",
        (player_ids,),
    ).fetchall()
    return {r["player_id"]: f"{r['first_name'][:1]}. {r['last_name']}" for r in rows}


def build_season(conn: psycopg.Connection, season_id: int) -> list[FeatureRow]:
    history = load_history(conn, season_id)
    players = load_players(conn, list(history))
    return [
        build_features(
            pid,
            season_id,
            rows,
            players.get(pid, {}).get("birth_date"),
            players.get(pid, {}).get("position"),
        )
        for pid, rows in history.items()
    ]


def save_features(conn: psycopg.Connection, rows: list[FeatureRow]) -> int:
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO model.skater_features
                (player_id, season_id, position_group, age, seasons_used, games_prior, features)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (player_id, season_id) DO UPDATE SET
                position_group = EXCLUDED.position_group, age = EXCLUDED.age,
                seasons_used = EXCLUDED.seasons_used, games_prior = EXCLUDED.games_prior,
                features = EXCLUDED.features, built_at = now()
            """,
            [
                (
                    r.player_id,
                    r.season_id,
                    r.position_group,
                    r.age,
                    r.seasons_used,
                    r.games_prior,
                    Jsonb(r.features),
                )
                for r in rows
            ],
        )
    conn.commit()
    return len(rows)


# ---------------------------------------------------------------- GAR and backtests

GAR_SITUATIONS = ("5on5", "5on4", "4on5")


def _f(value) -> float:
    try:
        return float(value) if value not in (None, "") else 0.0
    except (TypeError, ValueError):
        return 0.0


def load_skater_seasons(conn: psycopg.Connection, season_id: int) -> list[SkaterSeason]:
    """MoneyPuck regular-season rows for one season, one SkaterSeason per player."""
    rows = conn.execute(
        """
        SELECT player_id, situation, team, position, icetime_sec,
               on_ice_xgoals_for, on_ice_xgoals_against, data
          FROM core.moneypuck_skater_season
         WHERE season_id = %s AND game_type = 2
           AND situation IN ('all', '5on5', '5on4', '4on5')
        """,
        (season_id,),
    ).fetchall()
    by_player: dict[int, dict[str, dict]] = defaultdict(dict)
    for r in rows:
        by_player[r["player_id"]][r["situation"]] = r
    out = []
    for pid, sits in by_player.items():
        allrow = sits.get("all")
        pos = position_group(allrow["position"] if allrow else None)
        if allrow is None or pos is None:
            continue
        d = allrow["data"]
        out.append(
            SkaterSeason(
                player_id=pid,
                season_id=season_id,
                team=allrow["team"] or "",
                position_group=pos,
                toi_all_sec=_f(allrow["icetime_sec"]),
                situations={
                    s: SituationRow(
                        _f(sits[s]["icetime_sec"]),
                        _f(sits[s]["on_ice_xgoals_for"]),
                        _f(sits[s]["on_ice_xgoals_against"]),
                        _f(sits[s]["data"].get("OnIce_A_highDangerxGoals")),
                    )
                    for s in GAR_SITUATIONS
                    if s in sits
                },
                goals=_f(d.get("I_F_goals")),
                xgoals=_f(d.get("I_F_xGoals")),
                penalties_drawn=_f(d.get("penaltiesDrawn")),
                penalties_taken=_f(d.get("penalties")),
                takeaways=_f(d.get("I_F_takeaways")),
                giveaways=_f(d.get("I_F_giveaways")),
                blocks=_f(d.get("shotsBlockedByPlayer")),
                dz_starts=_f(d.get("I_F_dZoneShiftStarts")),
                oz_starts=_f(d.get("I_F_oZoneShiftStarts")),
                primary_assists=_f(d.get("I_F_primaryAssists")),
                on_gf=_f(d.get("OnIce_F_goals")),
                on_ga=_f(d.get("OnIce_A_goals")),
            )
        )
    return out


def save_gar(conn: psycopg.Connection, rows: list[GarRow]) -> int:
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO model.skater_gar (player_id, season_id, team, position_group, toi_sec,
                                          components, total, replacement, gar)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (player_id, season_id) DO UPDATE SET
                team = EXCLUDED.team, position_group = EXCLUDED.position_group,
                toi_sec = EXCLUDED.toi_sec, components = EXCLUDED.components,
                total = EXCLUDED.total, replacement = EXCLUDED.replacement,
                gar = EXCLUDED.gar, built_at = now()
            """,
            [
                (
                    r.player_id,
                    r.season_id,
                    r.team,
                    r.position_group,
                    r.toi_all_sec,
                    Jsonb(r.components),
                    r.total,
                    r.replacement,
                    r.gar,
                )
                for r in rows
            ],
        )
    conn.commit()
    return len(rows)


def season_progress(conn: psycopg.Connection, season_id: int) -> float | None:
    """Share of the season's regular-season games already played; None without a schedule."""
    row = conn.execute(
        """
        SELECT count(*) AS total,
               count(*) FILTER (WHERE game_state IN ('FINAL', 'OFF')) AS played
          FROM core.game
         WHERE season_id = %s AND game_type = 2
        """,
        (season_id,),
    ).fetchone()
    if not row or not row["total"]:
        return None
    return row["played"] / row["total"]


def complete_seasons_only(
    conn: psycopg.Connection, gar: dict[int, list[GarRow]]
) -> dict[int, list[GarRow]]:
    """Drop seasons still under way, so backtests and fits see whole seasons only."""
    out = {}
    for sid, rows in gar.items():
        p = season_progress(conn, sid)
        if p is None or p >= 1:
            out[sid] = rows
    return out


def load_gar(conn: psycopg.Connection) -> dict[int, list[GarRow]]:
    rows = conn.execute(
        """SELECT player_id, season_id, team, position_group, toi_sec, components,
                  total, replacement, gar FROM model.skater_gar"""
    ).fetchall()
    out: dict[int, list[GarRow]] = defaultdict(list)
    for r in rows:
        out[r["season_id"]].append(
            GarRow(
                player_id=r["player_id"],
                season_id=r["season_id"],
                team=r["team"],
                position_group=r["position_group"],
                toi_all_sec=float(r["toi_sec"]),
                # Rows saved before a component existed read it as zero.
                components={c: 0.0 for c in COMPONENTS}
                | {k: float(v) for k, v in r["components"].items()},
                total=float(r["total"]),
                replacement=float(r["replacement"]),
                gar=float(r["gar"]),
            )
        )
    return out


def save_backtest(
    conn: psycopg.Connection, logic: str, baseline: str, result: Comparison, params: dict
) -> int:
    seasons = {
        str(t): {"baseline": b, "candidate": c} for t, (b, c) in sorted(result.seasons.items())
    }
    row = conn.execute(
        """INSERT INTO model.backtest_run (logic, baseline, seasons, wins, passed, params)
           VALUES (%s, %s, %s, %s, %s, %s) RETURNING run_id""",
        (logic, baseline, Jsonb(seasons), result.wins, result.passed, Jsonb(params)),
    ).fetchone()
    conn.commit()
    return row["run_id"]


# ---------------------------------------------------------------- contract valuation


def load_caps(conn: psycopg.Connection) -> dict[int, tuple[float, float]]:
    """season_id -> (cap upper limit, league minimum salary)."""
    rows = conn.execute(
        """SELECT season_id, salary_cap_upper, league_min_salary FROM core.season
            WHERE salary_cap_upper IS NOT NULL AND league_min_salary IS NOT NULL"""
    ).fetchall()
    return {
        r["season_id"]: (float(r["salary_cap_upper"]), float(r["league_min_salary"])) for r in rows
    }


def load_birth_dates(conn: psycopg.Connection) -> dict:
    rows = conn.execute(
        "SELECT player_id, birth_date FROM core.player WHERE birth_date IS NOT NULL"
    ).fetchall()
    return {r["player_id"]: r["birth_date"] for r in rows}


def load_contracts(conn: psycopg.Connection) -> list[dict]:
    """Approved, non-voided contracts. stayed: signed with the team he was already on, as the
    approved proposal says; None if it does not."""
    return conn.execute(
        """SELECT c.contract_id, c.player_id, c.signing_date, c.start_season, c.length_years,
                  c.cap_hit, c.signing_status, c.expiry_status, c.years, r.stayed
             FROM contracts.contract c
             LEFT JOIN LATERAL (
                 SELECT (proposed ->> 're_signed_with_own_team')::boolean AS stayed
                   FROM contracts.review_item
                  WHERE contract_id = c.contract_id AND status = 'approved'
                  ORDER BY review_item_id DESC LIMIT 1
             ) r ON true
            WHERE c.status <> 'voided'"""
    ).fetchall()


def load_stat_samples(conn: psycopg.Connection) -> list[StatSample]:
    """GAR next to the box-score stats of the same regular season (for break-even maps)."""
    rows = conn.execute(
        """
        SELECT g.position_group, g.gar, n.goals, n.assists, n.points,
               n.toi_sec::float / NULLIF(n.games_played, 0) / 60 AS toi_per_game_min
          FROM model.skater_gar g
          JOIN core.nhl_skater_season n
            ON n.player_id = g.player_id AND n.season_id = g.season_id AND n.game_type = 2
         WHERE g.toi_sec >= 30000 AND n.games_played > 0
        """
    ).fetchall()
    return [
        StatSample(
            r["position_group"],
            float(r["gar"]),
            float(r["goals"] or 0),
            float(r["assists"] or 0),
            float(r["points"] or 0),
            float(r["toi_per_game_min"] or 0),
        )
        for r in rows
    ]


def save_values(
    conn: psycopg.Connection,
    season_id: int,
    market: Market,
    sigma_per60: float,
    rows: list[tuple[dict, Projection, Valuation]],
    breakeven: dict[int, BreakEven] | None = None,
    progress: float | None = None,
    season_view: list[tuple[dict, Projection, Valuation]] | None = None,
    to_date_view: list[tuple[dict, ToDate, Valuation]] | None = None,
    contract_view: list[tuple[dict, WholeContract, Valuation]] | None = None,
) -> int:
    conn.execute(
        """INSERT INTO model.market_fit (season_id, price_pct, rfa_discount_pct, n_contracts,
                                         sigma_per60)
           VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (season_id) DO UPDATE SET price_pct = EXCLUDED.price_pct,
               rfa_discount_pct = EXCLUDED.rfa_discount_pct, n_contracts = EXCLUDED.n_contracts,
               sigma_per60 = EXCLUDED.sigma_per60, built_at = now()""",
        (season_id, market.price_pct, market.rfa_discount_pct, market.n, sigma_per60),
    )
    conn.execute("DELETE FROM model.contract_value WHERE season_id = %s", (season_id,))
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO model.contract_value
                   (contract_id, season_id, player_id, cap_hit, projected_gar, gar_low, gar_high,
                    value, value_low, value_high, surplus, category, rfa_saving, factors,
                    components, value_low50, value_high50, realized_gar, realized_toi_sec,
                    gar_full, season_progress)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                       %s, %s, %s, %s)""",
            [
                (
                    c["contract_id"],
                    season_id,
                    c["player_id"],
                    c["cap_hit"],
                    p.gar,
                    p.gar_low,
                    p.gar_high,
                    v.value,
                    v.value_low,
                    v.value_high,
                    v.surplus,
                    v.category,
                    v.rfa_saving,
                    Jsonb(v.factors),
                    Jsonb(p.components | {"replacement": -p.replacement}),
                    v.value_low50,
                    v.value_high50,
                    p.realized_gar,
                    p.realized_toi_sec,
                    p.gar_full,
                    progress if p.realized_gar is not None else None,
                )
                for c, p, v in rows
            ],
        )
        be = breakeven or {}
        cur.executemany(
            """UPDATE model.contract_value
                  SET payback_season = %s, success_pct = %s, n_comparables = %s
                WHERE contract_id = %s AND season_id = %s""",
            [
                (b.payback_season, b.success_pct, b.n_comparables, cid, season_id)
                for cid, b in be.items()
            ],
        )
        cur.execute("DELETE FROM model.contract_breakeven WHERE season_id = %s", (season_id,))
        cur.executemany(
            """INSERT INTO model.contract_breakeven
                   (contract_id, season_id, year_season, cap, breakeven_gar, expected_gar,
                    required, expected)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                (
                    cid,
                    season_id,
                    y.season_id,
                    y.cap,
                    y.breakeven_gar,
                    y.expected_gar,
                    Jsonb(y.required),
                    Jsonb(y.expected),
                )
                for cid, b in be.items()
                for y in b.years
            ],
        )
        cur.execute(
            "DELETE FROM model.contract_value_view WHERE season_id = %s AND view = 'season'",
            (season_id,),
        )
        cur.executemany(
            """INSERT INTO model.contract_value_view
                   (contract_id, season_id, view, player_id, cap_hit, gar, gar_low, gar_high,
                    value, value_low, value_high, surplus, category, seasons, toi_sec,
                    factors, components)
               VALUES (%s, %s, 'season', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 1, %s,
                       %s, %s)""",
            [
                (
                    c["contract_id"],
                    season_id,
                    c["player_id"],
                    c["cap_hit"],
                    p.gar,
                    p.gar_low,
                    p.gar_high,
                    v.value,
                    v.value_low,
                    v.value_high,
                    v.surplus,
                    v.category,
                    p.toi_sec,
                    Jsonb(v.factors),
                    Jsonb(p.components | {"replacement": -p.replacement}),
                )
                for c, p, v in season_view or []
            ],
        )
        # "Contract so far": value, cap hit and surplus per season over `seasons` seasons;
        # gar is the GAR per season. Measured, so the range is the value itself.
        cur.execute(
            "DELETE FROM model.contract_value_view WHERE season_id = %s AND view = 'to_date'",
            (season_id,),
        )
        cur.executemany(
            """INSERT INTO model.contract_value_view
                   (contract_id, season_id, view, player_id, cap_hit, gar, gar_low, gar_high,
                    value, value_low, value_high, surplus, category, seasons, toi_sec,
                    factors, components)
               VALUES (%s, %s, 'to_date', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NULL,
                       %s, %s)""",
            [
                (
                    c["contract_id"],
                    season_id,
                    c["player_id"],
                    c["cap_hit"],
                    round(t.gar_per_season, 3),
                    round(t.gar_per_season, 3),
                    round(t.gar_per_season, 3),
                    v.value,
                    v.value_low,
                    v.value_high,
                    v.surplus,
                    v.category,
                    round(t.seasons, 2),
                    Jsonb(v.factors),
                    Jsonb({k: round(x, 3) for k, x in t.components.items()}),
                )
                for c, t, v in to_date_view or []
            ],
        )
        # "Whole contract": value, cap hit and surplus per season over the whole contract;
        # gar and its 90 % range per season.
        cur.execute(
            "DELETE FROM model.contract_value_view WHERE season_id = %s AND view = 'contract'",
            (season_id,),
        )
        cur.executemany(
            """INSERT INTO model.contract_value_view
                   (contract_id, season_id, view, player_id, cap_hit, gar, gar_low, gar_high,
                    value, value_low, value_high, surplus, category, seasons, toi_sec,
                    factors, components)
               VALUES (%s, %s, 'contract', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NULL,
                       %s, %s)""",
            [
                (
                    c["contract_id"],
                    season_id,
                    c["player_id"],
                    c["cap_hit"],
                    w.gar_per_season,
                    round(w.gar_per_season - Z90 * w.gar_sd, 3),
                    round(w.gar_per_season + Z90 * w.gar_sd, 3),
                    v.value,
                    v.value_low,
                    v.value_high,
                    v.surplus,
                    v.category,
                    w.seasons,
                    Jsonb(v.factors),
                    Jsonb({}),
                )
                for c, w, v in contract_view or []
            ],
        )
    conn.commit()
    return len(rows)


# ---------------------------------------------------------------- eval (2026-12-10)


def load_valued_rows(
    conn: psycopg.Connection, season_id: int, view: str | None = None
) -> list[ValuedRow]:
    """The saved valuation of a season, with names, positions and signing status.
    view: None = the projection (model.contract_value), else a saved value view.

    Position as in load_players (registry first, else the latest NHL season report);
    a row with no known skater position is left out rather than guessed."""
    source = (
        "model.contract_value cv"
        if view is None
        else "(SELECT * FROM model.contract_value_view WHERE view = %s) cv"
    )
    rows = conn.execute(
        f"""SELECT coalesce(p.first_name || ' ' || p.last_name, '') AS name,
                  COALESCE(p.position, latest.position) AS position,
                  c.signing_status, cv.cap_hit, cv.value, cv.surplus, cv.category
             FROM {source}
             JOIN contracts.contract c USING (contract_id)
             LEFT JOIN core.player p ON p.player_id = cv.player_id
             LEFT JOIN LATERAL (
                   SELECT position FROM core.nhl_skater_season n
                    WHERE n.player_id = cv.player_id ORDER BY season_id DESC LIMIT 1) latest ON true
            WHERE cv.season_id = %s""",
        (season_id,) if view is None else (view, season_id),
    ).fetchall()
    return [
        ValuedRow(
            r["name"],
            position_group(r["position"]),
            r["signing_status"],
            float(r["cap_hit"]),
            float(r["value"]),
            float(r["surplus"]),
            r["category"],
        )
        for r in rows
        if position_group(r["position"]) is not None
    ]


# A run with the model as shipped: no candidate logics, a price per position, no D multiplier.
BASELINE_PARAMS = {
    "logics": [],
    "price_by_position": True,  # Ville 2026-12-10
    "price_job": True,  # defencemen's minutes priced beside GAR, 2026-12-25
    "d_price_mult": 1.0,
    "gar_params": {},
}


def save_gar_build(conn: psycopg.Connection, season_id: int, params: dict) -> None:
    """Record the non-default GAR options a season's rows were built with."""
    conn.execute(
        """INSERT INTO model.gar_build (season_id, params) VALUES (%s, %s)
           ON CONFLICT (season_id) DO UPDATE SET params = EXCLUDED.params, built_at = now()""",
        (season_id, Jsonb(params)),
    )
    conn.commit()


def load_gar_params(conn: psycopg.Connection) -> dict:
    """The non-default GAR options in use: the union over seasons (a mixed build shows
    every option any season was built with)."""
    out: dict = {}
    for r in conn.execute("SELECT params FROM model.gar_build ORDER BY season_id"):
        out.update(r["params"])
    return out


def last_eval(conn: psycopg.Connection, season_id: int, baseline: bool = False) -> dict | None:
    """The newest saved eval for the season; with baseline=True, the newest run made
    with BASELINE_PARAMS, so a candidate run is not compared to another candidate."""
    sql = "SELECT metrics FROM model.eval_run WHERE season_id = %s"
    args: list = [season_id]
    if baseline:
        # Exact per key: jsonb containment would let [] match any logics list.
        for key, val in BASELINE_PARAMS.items():
            if key == "gar_params":
                # Runs saved before 2026-12-10 used the default GAR (no key).
                sql += " AND coalesce(params -> %s, '{}'::jsonb) = %s"
            else:
                sql += " AND params -> %s = %s"
            args += [key, Jsonb(val)]
    row = conn.execute(sql + " ORDER BY run_id DESC LIMIT 1", args).fetchone()
    return row["metrics"] if row else None


def save_eval(
    conn: psycopg.Connection, season_id: int, metrics: dict, params: dict, git_sha: str | None
) -> int:
    row = conn.execute(
        """INSERT INTO model.eval_run (season_id, git_sha, params, metrics)
           VALUES (%s, %s, %s, %s) RETURNING run_id""",
        (season_id, git_sha, Jsonb(params), Jsonb(metrics)),
    ).fetchone()
    conn.commit()
    return row["run_id"]


# ------------------------------------------------------------------ RAPM (2026-12-10)
def rapm_seasons(conn: psycopg.Connection) -> list[int]:
    """Seasons with loaded game feeds."""
    rows = conn.execute(
        "SELECT DISTINCT season_id FROM core.nhl_game_feed"
        " WHERE status = 'ok' AND game_type = 2 ORDER BY 1"
    ).fetchall()
    return [r["season_id"] for r in rows]


def load_goalie_ids(conn: psycopg.Connection) -> set[int]:
    rows = conn.execute(
        "SELECT player_id FROM core.moneypuck_goalie_season"
        " UNION SELECT player_id FROM core.nhl_goalie_season"
    ).fetchall()
    return {r["player_id"] for r in rows}


def iter_rapm_games(conn: psycopg.Connection, season_id: int, batch: int = 200):
    """The season's loaded regular-season games, as rapm.GameIn, a batch at a time
    (a season holds about a million shifts)."""
    games = conn.execute(
        """SELECT game_id, home_team_id, away_team_id FROM core.nhl_game_feed
            WHERE season_id = %s AND game_type = 2 AND status = 'ok'
              AND home_team_id IS NOT NULL AND away_team_id IS NOT NULL
            ORDER BY game_id""",
        (season_id,),
    ).fetchall()
    for i in range(0, len(games), batch):
        chunk = games[i : i + batch]
        ids = [g["game_id"] for g in chunk]
        shifts: dict[int, list] = defaultdict(list)
        for r in conn.execute(
            "SELECT game_id, player_id, team_id, period, start_sec, end_sec"
            " FROM core.nhl_shift WHERE game_id = ANY(%s)",
            (ids,),
        ):
            shifts[r["game_id"]].append(
                ShiftIn(r["player_id"], r["team_id"], r["period"], r["start_sec"], r["end_sec"])
            )
        events: dict[int, list] = defaultdict(list)
        for r in conn.execute(
            "SELECT game_id, game_sec, type_key, owner_team_id, zone_code FROM core.nhl_pbp_event"
            " WHERE game_id = ANY(%s) AND type_key IN ('faceoff', 'goal')",
            (ids,),
        ):
            events[r["game_id"]].append(
                EventIn(r["game_sec"], r["type_key"], r["owner_team_id"], r["zone_code"])
            )
        shots: dict[int, list] = defaultdict(list)
        for r in conn.execute(
            "SELECT game_id, game_sec, is_home, x_goal, home_skaters, away_skaters, empty_net,"
            " event FROM core.moneypuck_shot WHERE game_id = ANY(%s) AND game_type = 2",
            (ids,),
        ):
            shots[r["game_id"]].append(
                ShotIn(
                    r["game_sec"], r["is_home"], float(r["x_goal"]), r["home_skaters"],
                    r["away_skaters"], r["empty_net"], r["event"] == "GOAL",
                )
            )  # fmt: skip
        for g in chunk:
            gid = g["game_id"]
            yield GameIn(
                gid, g["home_team_id"], g["away_team_id"], shifts[gid], events[gid], shots[gid]
            )


def save_rapm(conn: psycopg.Connection, season_id: int, fit, games: int, diagnostics: dict) -> int:
    conn.execute("DELETE FROM model.skater_rapm WHERE season_id = %s", (season_id,))
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO model.skater_rapm (player_id, season_id, toi_sec, xgf60, xga60)"
            " VALUES (%s, %s, %s, %s, %s)",
            [
                (
                    p,
                    season_id,
                    fit.toi_sec.get(p, 0),
                    round(fit.xgf60[p], 4),
                    round(fit.xga60[p], 4),
                )
                for p in fit.xgf60
            ],  # fmt: skip
        )
    conn.execute(
        """INSERT INTO model.rapm_build (season_id, lambda, games, diagnostics)
           VALUES (%s, %s, %s, %s)
           ON CONFLICT (season_id) DO UPDATE SET lambda = EXCLUDED.lambda,
               games = EXCLUDED.games, diagnostics = EXCLUDED.diagnostics, built_at = now()""",
        (season_id, fit.lam, games, Jsonb(diagnostics)),
    )
    conn.commit()
    return len(fit.xgf60)


def load_rapm(conn: psycopg.Connection) -> dict[int, dict[int, tuple[float, float]]]:
    """season -> player -> (xgf60, xga60)."""
    out: dict[int, dict[int, tuple[float, float]]] = defaultdict(dict)
    for r in conn.execute("SELECT player_id, season_id, xgf60, xga60 FROM model.skater_rapm"):
        out[r["season_id"]][r["player_id"]] = (float(r["xgf60"]), float(r["xga60"]))
    return dict(out)


def load_box(conn: psycopg.Connection) -> dict[tuple[int, int], tuple[int, float, float]]:
    """(player_id, season_id) -> (games, points, toi_sec), regular season box score."""
    rows = conn.execute(
        """SELECT player_id, season_id, games_played, points, toi_sec
             FROM core.nhl_skater_season
            WHERE game_type = 2 AND games_played > 0"""
    ).fetchall()
    return {
        (r["player_id"], r["season_id"]): (
            int(r["games_played"]),
            float(r["points"] or 0),
            float(r["toi_sec"] or 0),
        )
        for r in rows
    }


def load_skater_facts(conn: psycopg.Connection) -> SkaterFacts:
    """Ice time by strength, career games, height and position, for the next contracts."""
    box = {
        (r["player_id"], r["season_id"]): Line(
            games=int(r["games_played"]),
            goals=float(r["goals"] or 0),
            points=float(r["points"] or 0),
            toi=float(r["toi_sec"] or 0),
            ev_toi=float(r["ev_toi_sec"] or 0),
            pp_toi=float(r["pp_toi_sec"] or 0),
            sh_toi=float(r["sh_toi_sec"] or 0),
            gar=0.0,
        )
        for r in conn.execute(
            """SELECT player_id, season_id, games_played, goals, points, toi_sec, ev_toi_sec,
                      pp_toi_sec, sh_toi_sec
                 FROM core.nhl_skater_season
                WHERE game_type = 2 AND games_played > 0 AND ev_toi_sec IS NOT NULL"""
        ).fetchall()
    }
    career: dict[int, dict[int, int]] = {}
    for r in conn.execute(
        """SELECT player_id, season_id, sum(games_played)::int AS games
             FROM core.skater_season_stats
            WHERE league = 'NHL' AND game_type = 2 GROUP BY player_id, season_id"""
    ).fetchall():
        career.setdefault(r["player_id"], {})[r["season_id"]] = r["games"] or 0
    players = conn.execute(
        "SELECT player_id, position, height_cm FROM core.player WHERE position <> 'G'"
    ).fetchall()
    return SkaterFacts(
        box=box,
        career=career,
        height_cm={r["player_id"]: float(r["height_cm"]) for r in players if r["height_cm"]},
        centres={r["player_id"] for r in players if r["position"] == "C"},
    )


def _offer(o: Offer | None) -> tuple[int | None, int | None]:
    return (round(o.aav), o.term) if o else (None, None)


def _reported(lk: Likely | None) -> Jsonb | None:
    if lk is None or lk.talks is None or lk.model is None:
        return None
    t = lk.talks
    return Jsonb(
        {
            "refused": round(t.refused),
            "asked": round(t.asked) if t.asked else None,
            "years": t.years,
            "as_of": t.as_of.isoformat(),
            "sources": t.sources,
            "model_aav": round(lk.model.aav),
            "model_term": lk.model.term,
        }
    )


def save_next_contracts(
    conn: psycopg.Connection,
    season_id: int,
    rows: list[NextContract],
    test: LooTest | None,
    goalies: GoalieList | None = None,
    walk: WalkForward | None = None,
) -> int:
    """Replace the season's next-contract predictions and their tests (Q1-Q8, 2026-12-11;
    goalies 2026-12-22)."""
    basis = {g.contract.player_id: g.basis for g in goalies.rows} if goalies else {}
    rows = rows + [g.contract for g in goalies.rows] if goalies else rows
    ids = sorted(
        {n.player_id for n in rows}
        | {nb.deal.player_id for n in rows if n.likely for nb in n.likely.neighbours}
    )
    names = {
        r["player_id"]: f"{r['first_name']} {r['last_name']}"
        for r in conn.execute(
            "SELECT player_id, first_name, last_name FROM core.player WHERE player_id = ANY(%s)",
            (ids,),
        ).fetchall()
    }
    conn.execute("DELETE FROM model.next_contract WHERE season_id = %s", (season_id,))
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO model.next_contract
                   (player_id, season_id, contract_id, position_group, fa_status, age,
                    deserved_aav, deserved_term, deserved_by_term, deserved_years,
                    likely_aav, likely_term, likely_cap_pct, comparables, n_comparables,
                    extension, goalie_basis, likely_by_term, likely_low, likely_high,
                    deserved_star, likely_stay_aav, likely_stay_term, likely_new_aav,
                    likely_new_term, likely_reported)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                       %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                (
                    n.player_id,
                    season_id,
                    n.contract_id,
                    n.position_group,
                    n.status,
                    n.age,
                    round(n.deserved.aav),
                    n.deserved.best_term,
                    Jsonb(
                        [
                            {"term": t, "aav": round(a)}
                            for t, a in sorted(n.deserved.aav_by_term.items())
                        ]
                    ),
                    Jsonb(
                        [
                            {
                                "season_id": y.season_id,
                                "cap": round(y.cap),
                                "gar": round(y.gar, 2),
                                "value": round(y.value),
                            }
                            for y in n.deserved.years
                        ]
                    ),
                    round(n.likely.aav) if n.likely else None,
                    n.likely.term if n.likely else None,
                    round(n.likely.cap_pct, 5) if n.likely else None,
                    Jsonb(
                        [
                            {
                                "player_id": nb.deal.player_id,
                                "name": names.get(nb.deal.player_id),
                                "signing_season": nb.deal.signing_season,
                                "status": nb.deal.status,
                                "age": round(nb.deal.age, 1),
                                "cap_hit": round(nb.deal.cap_hit),
                                "cap_pct": round(nb.deal.cap_pct, 5),
                                "aav_now": round(nb.deal.cap_pct * n.likely.aav / n.likely.cap_pct)
                                if n.likely.cap_pct
                                else round(nb.deal.cap_hit),
                                "term": nb.deal.term,
                                "points_per82": round(nb.deal.platform.points_per82, 1),
                                "toi_per_game": round(nb.deal.platform.toi_per_game, 1),
                                "similarity": round(nb.weight, 3),
                            }
                            for nb in n.likely.neighbours[:SHOWN]
                        ]
                        if n.likely
                        else []
                    ),
                    len(n.likely.neighbours) if n.likely else 0,
                    Jsonb(
                        {
                            "contract_id": n.extension.contract_id,
                            "cap_hit": round(n.extension.cap_hit),
                            "term": n.extension.term,
                            "cap_pct": round(n.extension.cap_pct, 5),
                        }
                    )
                    if n.extension
                    else None,
                    Jsonb(
                        {
                            "games": b.games,
                            "signal": round(b.signal, 3),
                            "low": round(b.low),
                            "high": round(b.high),
                        }
                    )
                    if (b := basis.get(n.player_id))
                    else None,
                    Jsonb(
                        [
                            {"term": t, "aav": round(a)}
                            for t, a in sorted(n.likely.aav_by_term.items())
                        ]
                    )
                    if n.likely and n.likely.aav_by_term
                    else None,
                    round(n.likely.low) if n.likely and n.likely.low is not None else None,
                    round(n.likely.high) if n.likely and n.likely.high is not None else None,
                    round(n.deserved.star),
                    *_offer(n.likely and n.likely.stay),
                    *_offer(n.likely and n.likely.new),
                    _reported(n.likely),
                )
                for n in rows
            ],
        )
    if test is not None:
        conn.execute(
            """INSERT INTO model.next_contract_test
                   (season_id, n_deals, mae_comparables, mae_market, passed, by_group,
                    walk_forward)
               VALUES (%s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (season_id) DO UPDATE SET n_deals = EXCLUDED.n_deals,
                   mae_comparables = EXCLUDED.mae_comparables,
                   mae_market = EXCLUDED.mae_market, passed = EXCLUDED.passed,
                   by_group = EXCLUDED.by_group, walk_forward = EXCLUDED.walk_forward,
                   built_at = now()""",
            (
                season_id,
                test.n,
                round(test.mae_comparables, 5),
                round(test.mae_market, 5),
                test.passed,
                Jsonb(
                    {g: [n, round(a, 5), round(b, 5)] for g, (n, a, b) in test.by_group.items()}
                    # term error in years: plain match, age-weighted match
                    | {"term_years": [test.n, round(test.mae_term, 3), round(test.mae_term_age, 3)]}
                ),
                Jsonb(
                    {
                        "n": walk.n,
                        "mae": round(walk.mae),
                        "mae_known_term": round(walk.mae_known_term),
                        "mae_first": round(walk.mae_first),
                        "bias": round(walk.bias),
                        "mae_term": round(walk.mae_term, 2),
                        "passed": walk.passed,
                    }
                )
                if walk
                else None,
            ),
        )
    # No fresh goalie test (too few deals, backtest failed): no old one left standing.
    conn.execute("DELETE FROM model.next_contract_goalie_test WHERE season_id = %s", (season_id,))
    if goalies is not None and (g := goalies.test) is not None:
        conn.execute(
            """INSERT INTO model.next_contract_goalie_test
                   (season_id, n_deals, mae_guess, mae_price, mae_status, mae_term,
                    mae_term_status, passed)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                season_id,
                g.n,
                round(g.mae_fit, 5),
                round(g.mae_price, 5),
                round(g.mae_mean, 5),
                round(g.mae_term, 3),
                round(g.mae_term_mean, 3),
                g.passed,
            ),
        )
    conn.commit()
    return len(rows)


# ---------------------------------------------------------------- forecast history (2026-12-25)


def save_forecast(
    conn: psycopg.Connection,
    season_id: int,
    params: dict,
    git_sha: str | None = None,
    progress: float | None = None,
    cap: float | None = None,
    markets: dict[str, Market] | None = None,
) -> tuple[int, int, int]:
    """Copy the season's saved values and next-contract predictions into the forecast
    history, all or nothing. Call after save_values and save_next_contracts: it reads what
    they saved, so the history is what the site showed. Returns (run_id, contracts, next
    contracts)."""
    with conn.transaction():
        run_id = conn.execute(
            """INSERT INTO model.forecast_run (season_id, git_sha, params, season_progress, cap,
                                               market, likely_shown)
               VALUES (%s, %s, %s, %s, %s, %s,
                       -- as the API decides it (routes._likely_shown)
                       CASE WHEN EXISTS (SELECT FROM model.next_contract_test
                                          WHERE season_id = %s AND passed)
                            THEN ARRAY['F', 'D'] ELSE '{}'::text[] END
                       || CASE WHEN EXISTS (SELECT FROM model.next_contract_goalie_test
                                             WHERE season_id = %s AND passed)
                               THEN ARRAY['G'] ELSE '{}'::text[] END) RETURNING run_id""",
            (
                season_id,
                git_sha,
                Jsonb(params),
                progress,
                cap,
                Jsonb(
                    {
                        pos: {
                            "price_pct": m.price_pct,
                            "rfa_discount_pct": m.rfa_discount_pct,
                            "base_pct": m.base_pct,
                            "ev_pct": m.ev_pct,
                            "sh_pct": m.sh_pct,
                        }
                        for pos, m in (markets or {}).items()
                    }
                ),
                season_id,
                season_id,
            ),
        ).fetchone()["run_id"]
        n = conn.execute(
            """INSERT INTO model.forecast_value
                   (run_id, contract_id, view, player_id, cap_hit, gar, gar_low, gar_high,
                    value, value_low, value_high, surplus, category, realized_gar, gar_full,
                    future_gar, value_low50, value_high50, components)
               SELECT %s, v.contract_id, 'projection', v.player_id, v.cap_hit, v.projected_gar,
                      v.gar_low, v.gar_high, v.value, v.value_low, v.value_high, v.surplus,
                      v.category, v.realized_gar, v.gar_full, b.future_gar,
                      v.value_low50, v.value_high50, v.components
                 FROM model.contract_value v
                 LEFT JOIN (
                       SELECT contract_id, jsonb_object_agg(year_season, expected_gar) AS future_gar
                         FROM model.contract_breakeven
                        WHERE season_id = %s AND year_season > season_id
                        GROUP BY contract_id) b USING (contract_id)
                WHERE v.season_id = %s""",
            (run_id, season_id, season_id),
        ).rowcount
        conn.execute(
            """INSERT INTO model.forecast_value
                   (run_id, contract_id, view, player_id, cap_hit, gar, gar_low, gar_high,
                    value, value_low, value_high, surplus, category, seasons)
               SELECT %s, contract_id, view, player_id, cap_hit, gar, gar_low, gar_high,
                      value, value_low, value_high, surplus, category, seasons
                 FROM model.contract_value_view WHERE season_id = %s""",
            (run_id, season_id),
        )
        n_next = conn.execute(
            """INSERT INTO model.forecast_next_contract
                   (run_id, player_id, contract_id, position_group, fa_status, deserved_aav,
                    deserved_term, deserved_by_term, deserved_years, likely_aav, likely_term,
                    likely_cap_pct, goalie_basis, extended, likely_by_term, likely_low,
                    likely_high, deserved_star, likely_stay_aav, likely_stay_term,
                    likely_new_aav, likely_new_term, likely_reported)
               SELECT %s, player_id, contract_id, position_group, fa_status, deserved_aav,
                      deserved_term, deserved_by_term, deserved_years, likely_aav, likely_term,
                      likely_cap_pct, goalie_basis, extension IS NOT NULL, likely_by_term,
                      likely_low, likely_high, deserved_star, likely_stay_aav,
                      likely_stay_term, likely_new_aav, likely_new_term,
                      likely_reported
                 FROM model.next_contract WHERE season_id = %s""",
            (run_id, season_id),
        ).rowcount
    conn.commit()
    return run_id, n, n_next


# ---------------------------------------------------------------- accuracy page (2026-12-25)


def save_accuracy(
    conn: psycopg.Connection,
    season_id: int,
    walk: WalkForward | None,
    ranges: Mapping[str, Mapping[int, Coverage]],
) -> int:
    """Replace the season's tested deals and range results. ranges: by player type
    ("skater", "goalie"), then tested season. Deals without a signing date are left out: which
    deals came before them is unknown."""
    deals = [t for t in walk.deals if t.deal.dated] if walk else []
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("DELETE FROM model.deal_test WHERE season_id = %s", (season_id,))
        cur.execute("DELETE FROM model.range_test WHERE season_id = %s", (season_id,))
        cur.executemany(
            """INSERT INTO model.deal_test
                   (season_id, contract_id, player_id, signed, position_group, fa_status, term,
                    paid, predicted, predicted_term, predicted_known_term, simple_guess)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                (
                    season_id,
                    t.deal.contract_id,
                    t.deal.player_id,
                    t.deal.signed,
                    "D" if t.deal.profile.defence else "F",
                    "RFA" if t.deal.rfa else "UFA",
                    t.deal.term,
                    round(t.deal.pay * t.deal.cap),
                    round(t.predicted * t.deal.cap),
                    t.predicted_term,
                    round(t.known_term * t.deal.cap),
                    round(t.first * t.deal.cap),
                )
                for t in deals
            ],
        )
        cur.executemany(
            """INSERT INTO model.range_test
                   (season_id, player_type, tested_season, n, within50, within90, below90)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            [
                (season_id, kind, tested, c.n, c.within50, c.within90, c.below90)
                for kind, by_season in ranges.items()
                for tested, c in by_season.items()
            ],
        )
    conn.commit()
    return len(deals)


# ---------------------------------------------------------------- goalies (2026-12-11)


def load_goalie_seasons(conn: psycopg.Connection) -> dict[int, list[GoalieSeason]]:
    """MoneyPuck all-situations regular-season goalie rows, by season."""
    rows = conn.execute(
        """SELECT player_id, season_id, team, games_played, icetime_sec,
                  low_danger_xgoals, medium_danger_xgoals, high_danger_xgoals,
                  low_danger_goals, medium_danger_goals, high_danger_goals
             FROM core.moneypuck_goalie_season
            WHERE game_type = 2 AND situation = 'all' AND icetime_sec > 0"""
    ).fetchall()
    out: dict[int, list[GoalieSeason]] = defaultdict(list)
    for r in rows:
        out[r["season_id"]].append(
            GoalieSeason(
                player_id=r["player_id"],
                season_id=r["season_id"],
                team=r["team"] or "?",
                toi_sec=_f(r["icetime_sec"]),
                games=int(r["games_played"] or 0),
                xg={d: _f(r[f"{d}_xgoals"]) for d in DANGERS},
                goals={d: _f(r[f"{d}_goals"]) for d in DANGERS},
            )
        )
    return out


def load_goalie_players(conn: psycopg.Connection) -> set[int]:
    """Players registered as goalies (their contracts are valued by the goalie model)."""
    rows = conn.execute("SELECT player_id FROM core.player WHERE position = 'G'").fetchall()
    return {r["player_id"] for r in rows}


def save_goalie_test(
    conn: psycopg.Connection, season_id: int, test: GoalieTest, details: dict
) -> None:
    conn.execute(
        """INSERT INTO model.goalie_test (season_id, k_mult, n_goalie_seasons, seasons_better,
                                          seasons_tested, passed, sigma, details)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (season_id) DO UPDATE SET k_mult = EXCLUDED.k_mult,
               n_goalie_seasons = EXCLUDED.n_goalie_seasons,
               seasons_better = EXCLUDED.seasons_better,
               seasons_tested = EXCLUDED.seasons_tested, passed = EXCLUDED.passed,
               sigma = EXCLUDED.sigma, details = EXCLUDED.details, built_at = now()""",
        (
            season_id,
            test.k_mult,
            test.n,
            test.better,
            len(test.seasons),
            test.passed,
            test.sigma,
            Jsonb(details),
        ),
    )
    conn.commit()
