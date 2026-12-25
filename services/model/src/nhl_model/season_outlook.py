"""What the trade simulator needs to play the rest of the season (nhl-model game-forecast).

One row per season: every team's points and strength, who plays for it, and the games left.
The browser plays the season on with and without a trade (services/frontend/src/playoffOdds.ts).
The chances without a trade are also saved by day, so they can be compared with how the season
really ends: they cannot be made afterwards.
"""

from __future__ import annotations

import logging
from collections import Counter
from datetime import date, timedelta

import psycopg
from psycopg.types.json import Jsonb

from nhl_model.game_forecast import MIN_SKATERS, SeasonState, pick_lineup
from nhl_model.game_model import DEFAULT_TOI
from nhl_model.playoffs import (
    Chances,
    Fixture,
    Record,
    form,
    goalie_rate,
    qualified,
    record_after,
    simulate,
)

log = logging.getLogger("nhl.model.outlook")

RUNS = 10_000
# From nhl-model playoff-test, docs/model-games.md. The shootout share is counted from the
# schedule since 2018-19.
CHANCES = Chances(past_regulation=0.22, overtime_slope=0.4, shootout=0.33)
SPREAD = 0.2  # sd of a team around its strength for the rest of the season, log-odds
EFFECT_SE = 0.3  # a lineup's effect on results: standard error as a share of the effect
GOALIE_EFFECT_SE = 0.8  # the same for goalies; the test could not pin it down, so a judgment
SKATER_SD = 0.3  # what the estimate of a skater's GAR per hour misses
GOALIE_SD = 0.02  # the same for a goalie's rate; a judgment, the test found less


def team_side(now: SeasonState, team: str, day: date) -> dict | None:
    """A team's players and the parts of its strength; None without a lineup."""
    state, coef = now.state, now.model.fit.coef
    t = state.team(team)
    roster = now.rosters.get(team, [])
    playing = set(pick_lineup(t.last_skaters, roster, state.toi))
    if len(playing) < MIN_SKATERS:
        return None
    starts = Counter(t.starters)
    goalies = [
        {
            "player_id": p.player_id,
            "rate": round(state.goalie_rate(p.player_id, day), 4),
            "starts": starts[p.player_id],
        }
        for p in roster
        if p.position == "G"
    ]
    base = state.lineup_value(playing, now.quality) if t.lineup_base is None else t.lineup_base
    rate = goalie_rate({g["player_id"]: g["rate"] for g in goalies}, starts)
    return {
        "team": team,
        # log-odds before any trade
        "strength": round(
            form(state, now.model.fit, team) + coef["lineup"] * base + coef["goalie"] * rate, 4
        ),
        "skaters": [
            {
                "player_id": p.player_id,
                "position": p.position,
                "seconds": round(state.toi.get(p.player_id, DEFAULT_TOI)),
                "gar60": round(now.quality.get(p.player_id, 0.0), 4),
                "plays": p.player_id in playing,
            }
            for p in roster
            if p.position != "G"
        ],
        "goalies": goalies,
    }


def _season(conn: psycopg.Connection, season_id: int) -> list[dict]:
    """Every regular-season game, and whether it is finished."""
    return conn.execute(
        """SELECT game_id, game_date, trim(home_team) AS home, trim(away_team) AS away,
                  game_state IN ('OFF', 'FINAL') AND home_score IS NOT NULL
                  AND away_score IS NOT NULL AS done
             FROM core.game
            WHERE season_id = %s AND game_type = 2 AND game_state IS DISTINCT FROM 'CNCL'
            ORDER BY game_date, start_time_utc, game_id""",
        (season_id,),
    ).fetchall()


def build(conn: psycopg.Connection, now: SeasonState, today: date) -> tuple[dict, dict] | None:
    """(what the browser gets, chance to make the playoffs by team)."""
    schedule = _season(conn, now.season_id)
    teams = sorted({r[w] for r in schedule for w in ("home", "away")})
    groups = {
        r["team"]: (r["conference"], r["division"])
        for r in conn.execute(
            """SELECT trim(team_abbrev) AS team, conference, division FROM core.team
                WHERE conference IS NOT NULL AND division IS NOT NULL"""
        ).fetchall()
    }
    left = [r for r in schedule if not r["done"]]
    sides = {t: team_side(now, t, today) for t in teams}
    missing = [t for t in teams if sides[t] is None or t not in groups]
    if not left or missing:
        log.warning("no season outlook: %d games left, teams missing: %s", len(left), missing)
        return None
    records = {t: Record() for t in teams}
    for g in now.played:
        record_after(records, g)
    fit = now.model.fit
    days = {(r[w], r["game_date"]) for r in schedule for w in ("home", "away")}
    yesterday = timedelta(days=1)
    fixtures = [
        Fixture(
            r["home"], r["away"],
            fit.intercept
            + fit.coef["b2b_home"] * ((r["home"], r["game_date"] - yesterday) in days)
            + fit.coef["b2b_away"] * ((r["away"], r["game_date"] - yesterday) in days),
        )
        for r in left
    ]  # fmt: skip
    order, _, key = simulate(
        records, fixtures, {t: s["strength"] for t, s in sides.items() if s}, SPREAD, CHANCES, RUNS
    )
    made = qualified(order, key, groups).mean(axis=0)
    at = {t: i for i, t in enumerate(teams)}
    detail = {
        "teams": [
            side
            | {
                "conference": groups[t][0],
                "division": groups[t][1],
                "points": records[t].points,
                "reg_wins": records[t].reg_wins,
                "row": records[t].row,
            }
            for t, side in sides.items()
            if side
        ],
        # indexes into teams, and home ice with rest in log-odds
        "games": [[at[f.home], at[f.away], round(f.edge, 4)] for f in fixtures],
        "coef": {
            "lineup": round(fit.coef["lineup"] + fit.coef["lineup_change"], 5),
            "goalie": round(fit.coef["goalie"], 5),
        },
        "chances": {
            "past_regulation": CHANCES.past_regulation,
            "overtime_slope": CHANCES.overtime_slope,
            "shootout": CHANCES.shootout,
        },
        "spread": SPREAD,
        "error": {
            "effect": EFFECT_SE,
            "goalie_effect": GOALIE_EFFECT_SE,
            "skater": SKATER_SD,
            "goalie": GOALIE_SD,
        },
    }
    return detail, {t: float(p) for t, p in zip(order, made, strict=True)}


def run(conn: psycopg.Connection, now: SeasonState, today: date | None = None) -> dict[str, int]:
    today = today or date.today()
    got = build(conn, now, today)
    if got is None:
        # Season over or a team missing: an old outlook would look like today's.
        conn.execute("DELETE FROM model.season_outlook WHERE season_id = %s", (now.season_id,))
        conn.commit()
        return {"teams": 0, "games_left": 0}
    detail, chances = got
    conn.execute(
        """INSERT INTO model.season_outlook (season_id, detail) VALUES (%s, %s)
           ON CONFLICT (season_id) DO UPDATE SET detail = EXCLUDED.detail, built_at = now()""",
        (now.season_id, Jsonb(detail)),
    )
    for team, p in chances.items():
        conn.execute(
            """INSERT INTO model.playoff_chance (season_id, as_of, team_abbrev, chance)
               VALUES (%s, %s, %s, %s)
               ON CONFLICT (season_id, as_of, team_abbrev) DO UPDATE SET chance = EXCLUDED.chance""",
            (now.season_id, today, team, round(p, 4)),
        )
    conn.commit()
    out = {"teams": len(chances), "games_left": len(detail["games"])}
    log.info("season outlook: %s", out)
    return out
