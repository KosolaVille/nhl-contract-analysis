"""Forecasts of the coming games with the fitted game model (nhl-model game-forecast).

The season so far is replayed on top of the state saved with the fit, so the server needs
only this season's box scores and shots. The lineup is the one that played last, without
players who have since left the team; the starter is the likely one. Tonight's real lineup
can differ, and the page says so.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from importlib import resources

import psycopg
from psycopg.types.json import Jsonb

from nhl_model import paper_bets
from nhl_model.bet_model import total_features
from nhl_model.game_model import (
    DEFAULT_TOI,
    GameModel,
    PlayedGame,
    Shot,
    Side,
    State,
    player_quality,
    seasons_before,
    shot_totals,
)

log = logging.getLogger("nhl.model.games")

DAYS_AHEAD = 7
FORWARDS, DEFENCE = 12, 6
MIN_SKATERS = 16


@dataclass(frozen=True)
class RosterPlayer:
    player_id: int
    position: str  # F, D or G


@dataclass(frozen=True)
class Coming:
    game_id: int
    season_id: int
    day: date
    home: str
    away: str
    b2b: tuple[bool, bool]


def load_model() -> GameModel:
    return GameModel.loads(
        resources.files("nhl_model").joinpath("game_model.json").read_text("utf-8")
    )


def pick_lineup(
    last: Iterable[int], roster: Iterable[RosterPlayer], minutes: Mapping[int, float]
) -> list[int]:
    """The skaters of the last game who are still on the team, filled up to 12 forwards and
    6 defencemen (or the 11 and 7 that played) with the ones who usually play the most."""
    pos = {p.player_id: p.position for p in roster}
    stayed = [p for p in last if pos.get(p) in ("F", "D")]
    n_f = sum(pos[p] == "F" for p in stayed)
    n_d = len(stayed) - n_f
    want_d = 7 if n_d == 7 else DEFENCE
    want = {"F": FORWARDS + DEFENCE - want_d, "D": want_d}
    have = {"F": n_f, "D": n_d}
    bench = sorted(
        (p for p, x in pos.items() if x != "G" and p not in stayed),
        key=lambda p: (-minutes.get(p, 0.0), p),
    )
    for p in bench:
        if len(stayed) >= FORWARDS + DEFENCE:  # 13 and 5 played
            break
        if have[pos[p]] < want[pos[p]]:
            stayed.append(p)
            have[pos[p]] += 1
    return stayed


def forecast(
    model: GameModel, state: State, game: Coming, quality: Mapping[int, float],
    rosters: Mapping[str, list[RosterPlayer]],
) -> tuple[float, dict] | None:  # fmt: skip
    """The home team's chance and the detail behind it; None without two lineups."""
    sides, starters, lineups = [], [], []
    for abbrev in (game.home, game.away):
        t = state.team(abbrev)
        roster = rosters.get(abbrev, [])
        skaters = pick_lineup(t.last_skaters, roster, state.toi)
        if len(skaters) < MIN_SKATERS:
            return None
        keepers = [p.player_id for p in roster if p.position == "G"]
        # Before the first start of the season: the one who has faced the most lately.
        starter = state.likely_starter(abbrev, game.day, keepers) or max(
            keepers, key=lambda g: state.goalies.get(g, (None, 0.0, 0.0))[1], default=None
        )
        lineups.append(skaters)
        starters.append(starter)
        playing = set(skaters)
        sides.append(
            {
                "team": abbrev,
                "base": round(
                    state.lineup_value(skaters, quality)
                    if t.lineup_base is None
                    else t.lineup_base,
                    4,
                ),
                "starter": starter,
                "skaters": [
                    {
                        "player_id": p.player_id,
                        "position": p.position,
                        "seconds": round(state.toi.get(p.player_id, DEFAULT_TOI)),
                        "gar60": round(quality.get(p.player_id, 0.0), 4),
                        "plays": p.player_id in playing,
                    }
                    for p in roster
                    if p.position != "G"
                ],
                "goalies": [
                    {"player_id": g, "rate": round(state.goalie_rate(g, game.day), 4)}
                    for g in keepers
                ],
            }
        )
    x = state.features(
        game.day, game.home, game.away, (lineups[0], lineups[1]), (starters[0], starters[1]),
        quality, game.b2b,
    )  # fmt: skip
    p = model.fit.probability(x)
    c = model.fit.coef
    detail = {
        "home": sides[0],
        "away": sides[1],
        "coef": {k: round(c[k], 5) for k in ("lineup", "lineup_change", "goalie")},
        # log-odds that do not depend on who plays
        "ice": round(model.fit.intercept, 5),
        "form": round(sum(c[k] * x[k] for k in ("xg", "goals", "win_pct")), 5),
        "rest": round(sum(c[k] * x[k] for k in ("b2b_home", "b2b_away")), 5),
    }
    return p, detail


# ---------------------------------------------------------------- database
def _gar(conn: psycopg.Connection, season_id: int) -> dict[int, dict[int, tuple[float, float]]]:
    out: dict[int, dict[int, tuple[float, float]]] = defaultdict(dict)
    for r in conn.execute(
        "SELECT season_id, player_id, gar, toi_sec FROM model.skater_gar WHERE season_id = ANY(%s)",
        (seasons_before(season_id),),
    ).fetchall():
        out[r["season_id"]][r["player_id"]] = (float(r["gar"]), float(r["toi_sec"]))
    return out


def _played(
    conn: psycopg.Connection, season_id: int, shares: Mapping[int, float]
) -> list[PlayedGame]:
    shots: dict[int, list[Shot]] = defaultdict(list)
    for r in conn.execute(
        """SELECT game_id, is_home, x_goal, event, home_skaters, away_skaters,
                  home_goals, away_goals
             FROM core.moneypuck_shot
            WHERE season_id = %s AND game_type = 2 AND period <= 4 AND NOT empty_net""",
        (season_id,),
    ).fetchall():
        shots[r["game_id"]].append(
            Shot(
                r["is_home"],
                float(r["x_goal"]),
                r["event"] == "GOAL",
                r["home_skaters"] == 5 and r["away_skaters"] == 5,
                (r["home_goals"] or 0) - (r["away_goals"] or 0),
            )
        )
    skaters: dict = defaultdict(dict)
    keepers: dict = defaultdict(dict)
    starters: dict = {}
    for r in conn.execute(
        """SELECT p.game_id, trim(p.team_abbrev) AS team, p.player_id, p.position, p.toi_sec,
                  p.starter
             FROM core.game_player p JOIN core.game g USING (game_id)
            WHERE g.season_id = %s AND g.game_type = 2""",
        (season_id,),
    ).fetchall():
        key = (r["game_id"], r["team"])
        if r["position"] == "G":
            keepers[key][r["player_id"]] = float(r["toi_sec"] or 0)
            if r["starter"]:
                starters[key] = r["player_id"]
        else:
            skaters[key][r["player_id"]] = float(r["toi_sec"] or 0)
    out = []
    for r in conn.execute(
        """SELECT game_id, season_id, game_date, trim(home_team) AS home, trim(away_team) AS away,
                  home_score, away_score, last_period_type
             FROM core.game
            WHERE season_id = %s AND game_type = 2 AND game_state IN ('OFF', 'FINAL')
              AND home_score IS NOT NULL AND away_score IS NOT NULL
            ORDER BY game_date, start_time_utc, game_id""",
        (season_id,),
    ).fetchall():
        gid = r["game_id"]
        got = shot_totals(shots[gid], shares) if gid in shots else ((None,) * 3,) * 2
        sides = [
            Side(
                r[who], r[f"{who}_score"], *got[i],
                skaters.get((gid, r[who]), {}), keepers.get((gid, r[who]), {}),
                starters.get((gid, r[who])),
            )
            for i, who in enumerate(("home", "away"))
        ]  # fmt: skip
        out.append(
            PlayedGame(
                gid,
                season_id,
                r["game_date"],
                sides[0],
                sides[1],
                r["last_period_type"] != "REG",
                r["last_period_type"] == "SO",
            )
        )
    return out


def _coming(conn: psycopg.Connection, season_id: int, today: date) -> list[Coming]:
    rows = conn.execute(
        """SELECT game_id, game_date, trim(home_team) AS home, trim(away_team) AS away,
                  game_state NOT IN ('OFF', 'FINAL', 'LIVE', 'CRIT')
                  AND (start_time_utc IS NULL OR start_time_utc > now()) AS open
             FROM core.game
            WHERE season_id = %s AND game_type = 2 AND game_date BETWEEN %s AND %s
            ORDER BY game_date, start_time_utc, game_id""",
        (season_id, today - timedelta(days=2), today + timedelta(days=DAYS_AHEAD)),
    ).fetchall()
    days = {(r[who], r["game_date"]) for r in rows for who in ("home", "away")}
    one = timedelta(days=1)
    return [
        Coming(
            r["game_id"], season_id, r["game_date"], r["home"], r["away"],
            ((r["home"], r["game_date"] - one) in days, (r["away"], r["game_date"] - one) in days),
        )
        for r in rows
        if r["open"]
    ]  # fmt: skip


def _rosters(conn: psycopg.Connection, season_id: int) -> dict[str, list[RosterPlayer]]:
    """Players on the NHL roster now; one sent down or waived is no longer there.
    A team's roster is saved in one go and read twice a day, so an hour tells the reads apart."""
    out: dict[str, list[RosterPlayer]] = defaultdict(list)
    for r in conn.execute(
        """SELECT player_id, trim(p.current_team_abbrev) AS team,
                  CASE WHEN p.position IN ('C', 'L', 'R') THEN 'F' ELSE p.position::text END AS pos
             FROM core.player p JOIN core.roster_entry r USING (player_id)
            WHERE r.season_id = %s AND r.team_abbrev = p.current_team_abbrev
              AND p.position IS NOT NULL
              AND r.last_seen_at >= (SELECT max(l.last_seen_at) - interval '1 hour'
                                       FROM core.roster_entry l
                                      WHERE l.season_id = r.season_id
                                        AND l.team_abbrev = r.team_abbrev)
            ORDER BY player_id""",
        (season_id,),
    ).fetchall():
        out[r["team"]].append(RosterPlayer(r["player_id"], r["pos"]))
    return out


@dataclass(frozen=True)
class SeasonState:
    """The season so far replayed on the fitted model: what every forecast starts from."""

    season_id: int
    model: GameModel
    state: State
    quality: dict[int, float]
    played: list[PlayedGame]
    rosters: dict[str, list[RosterPlayer]]


def season_state(conn: psycopg.Connection, season_id: int) -> SeasonState:
    model = load_model()
    if model.state.season_id != seasons_before(season_id)[0]:
        raise ValueError(
            f"the game model ends with {model.state.season_id}: fit it again for {season_id}"
        )
    quality = player_quality(_gar(conn, season_id), season_id)
    if not quality:
        raise ValueError("no GAR for the seasons before; run nhl-model gar first")
    played = _played(conn, season_id, model.shares)
    state = model.state
    state.start_season(season_id)
    for g in played:
        state.update(g, quality)
    return SeasonState(season_id, model, state, quality, played, _rosters(conn, season_id))


def run(
    conn: psycopg.Connection,
    season_id: int,
    today: date | None = None,
    now: SeasonState | None = None,
) -> dict[str, int]:
    """Forecast every game of the next days. Rows of games that have started are not touched."""
    today = today or date.today()
    now = now or season_state(conn, season_id)
    bets = paper_bets.load_model()
    saved = skipped = 0
    for game in _coming(conn, season_id, today):
        got = forecast(now.model, now.state, game, now.quality, now.rosters)
        if got is None:
            skipped += 1
            continue
        # For the paper bets on total goals; not on the page.
        goals = bets.mean_goals(total_features(now.state, game.home, game.away))
        conn.execute(
            """INSERT INTO model.game_forecast (game_id, season_id, home_win, detail)
               VALUES (%s, %s, %s, %s)
               ON CONFLICT (game_id) DO UPDATE SET season_id = EXCLUDED.season_id,
                   home_win = EXCLUDED.home_win, detail = EXCLUDED.detail, built_at = now()""",
            (game.game_id, season_id, round(got[0], 4), Jsonb(got[1] | {"goals": round(goals, 3)})),
        )
        saved += 1
    conn.commit()
    with_players = sum(bool(g.home.skaters and g.away.skaters) for g in now.played)
    out = {
        "played": len(now.played), "with_lineups": with_players, "forecasts": saved,
        "skipped": skipped,
    }  # fmt: skip
    log.info("game forecasts: %s", out)
    return out
