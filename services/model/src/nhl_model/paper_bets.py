"""Decides and settles the paper bets (nhl-model paper-bets). No real bets are placed.

Run right after `nhl-ingest odds` has saved new odds. Each market of a game is decided once,
from the first odds after the day's forecast, and never changed; docs/paper-bets.md.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import UTC, datetime, time, timedelta
from importlib import resources
from math import log as ln
from math import sqrt

import psycopg

from nhl_model.bet_model import (
    BetModel,
    Quote,
    choose,
    expected_return,
    market,
    outcome,
    profit,
)

log = logging.getLogger("nhl.model.bets")

KINDS = ("winner", "puck_line", "total")
# The betting day of nhl_ingest.odds: from the morning call to the next one.
MORNING = time(9, 0)
MORNING_LASTS = timedelta(hours=6)
FORECAST_AGE = timedelta(hours=7)  # before the morning call: made the same day
ODDS_AGE = timedelta(minutes=30)
CLOSING = timedelta(minutes=45)  # odds this close to the start are the closing odds
MOVED = timedelta(hours=36)  # a game played this much later returns the bets


def load_model() -> BetModel:
    return BetModel.loads(
        resources.files("nhl_model").joinpath("bet_model.json").read_text("utf-8")
    )


def _allowed(kind: str, point: float) -> bool:
    if kind == "puck_line":
        return abs(point) == 1.5
    return (2 * point).is_integer()  # quarter lines split the stake in two


def _quotes(conn: psycopg.Connection, game_id: int, at: datetime) -> dict[str, list[Quote]]:
    out: dict[str, list[Quote]] = defaultdict(list)
    for r in conn.execute(
        """SELECT book, market, point, price_a, price_b FROM core.game_odds
            WHERE game_id = %s AND fetched_at = %s ORDER BY book""",
        (game_id, at),
    ).fetchall():
        q = Quote(r["book"], float(r["point"]), float(r["price_a"]), float(r["price_b"]))
        if _allowed(r["market"], q.point):
            out[r["market"]].append(q)
    return out


def _chance(
    model: BetModel, kind: str, point: float, home_win: float, goals: float | None
) -> tuple[float, float] | None:
    """(chance of home or over when the bet stands, chance of a returned bet)."""
    if kind == "winner":
        return home_win, 0.0
    if kind == "puck_line":
        return model.puck_line(home_win, point), 0.0
    return None if goals is None else model.total(goals, point)


def decide(conn: psycopg.Connection, model: BetModel, now: datetime) -> tuple[int, int]:
    """(markets looked at, bets). Only from the morning's odds, the first of the betting day, and
    only the games of that day: the calls just before games are for the closing odds."""
    opened = datetime.combine(now.date(), MORNING, UTC)
    first = conn.execute(
        """SELECT min(fetched_at) AS at FROM core.odds_fetch
            WHERE ok AND fetched_at >= %s AND fetched_at <= %s""",
        (opened, now),
    ).fetchone()["at"]
    if first is None or first >= opened + MORNING_LASTS or now - first > ODDS_AGE:
        return 0, 0
    games = conn.execute(
        """SELECT g.game_id, g.season_id, g.start_time_utc AS start_at, f.home_win,
                  (f.detail->>'goals')::float AS goals,
                  ARRAY(SELECT b.market FROM model.paper_bet b WHERE b.game_id = g.game_id) AS done
             FROM core.game g
             JOIN model.game_forecast f USING (game_id)
            WHERE g.game_type = 2 AND g.start_time_utc > %(now)s AND g.start_time_utc < %(ends)s
              AND f.built_at > %(built)s AND f.built_at < %(first)s
            ORDER BY g.game_id""",
        {
            "now": now,
            "ends": opened + timedelta(days=1),
            "built": opened - FORECAST_AGE,
            "first": first,
        },
    ).fetchall()
    seen = bets = 0
    for g in games:
        quotes = _quotes(conn, g["game_id"], first)
        for kind in KINDS:
            m = None if kind in g["done"] else market(quotes[kind])
            chance = m and _chance(model, kind, m.point, float(g["home_win"]), g["goals"])
            if m is None or chance is None:
                continue
            p, push = chance
            bet, edge = choose(p, push, m)
            conn.execute(
                """INSERT INTO model.paper_bet (game_id, market, season_id, decided_at, odds_at,
                       start_at, point, books, p_model, p_market, p_push, price_a, price_b,
                       best_a, best_b, bet, edge)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (g["game_id"], kind, g["season_id"], now, first, g["start_at"], m.point,
                 m.books, round(p, 4), round(m.p, 4), round(push, 4), m.price_a, m.price_b,
                 m.best_a, m.best_b, bet, round(edge, 4)),
            )  # fmt: skip
            seen += 1
            bets += bet is not None
    return seen, bets


def _closing(
    conn: psycopg.Connection, model: BetModel, game_id: int, start: datetime | None, kind: str,
    point: float,
) -> float | None:  # fmt: skip
    """The market's chance just before the start, for the line of the bet."""
    if start is None:
        return None
    row = conn.execute(
        """SELECT max(fetched_at) AS at FROM core.game_odds
            WHERE game_id = %s AND fetched_at < %s AND fetched_at >= %s""",
        (game_id, start, start - CLOSING),
    ).fetchone()
    if row["at"] is None:
        return None
    quotes = _quotes(conn, game_id, row["at"])[kind]
    same = market(quotes, point)
    if same is not None:
        return same.p
    moved = market(quotes)  # leaving these out would hide the biggest moves
    return None if moved is None else model.other_line(kind, moved.point, moved.p, point)


def settle(conn: psycopg.Connection, model: BetModel, now: datetime) -> int:
    n = 0
    for r in conn.execute(
        """SELECT b.*, g.start_time_utc, g.home_score, g.away_score,
                  g.game_state IN ('OFF', 'FINAL') AND g.home_score IS NOT NULL
                  AND g.away_score IS NOT NULL AND g.home_score <> g.away_score AS final
             FROM model.paper_bet b JOIN core.game g USING (game_id)
            WHERE b.settled_at IS NULL AND b.start_at < %s ORDER BY b.game_id, b.market""",
        (now,),
    ).fetchall():
        start = r["start_time_utc"]
        moved = start is not None and abs(start - r["start_at"]) > MOVED
        if not r["final"] and not moved:
            continue  # a result may be late; a cancelled game stays open
        kind, point = r["market"], float(r["point"])
        if not moved:
            result = outcome(kind, point, r["home_score"], r["away_score"])
            close = _closing(conn, model, r["game_id"], start, kind, point)
        else:
            result, close = "void", None
        bet = r["bet"]
        got = [
            profit(bet, result, float(r[f"{which}_{bet}"])) if bet else None
            for which in ("price", "best")
        ]
        conn.execute(
            """UPDATE model.paper_bet SET outcome = %s, p_close = %s, profit = %s,
                      profit_best = %s, settled_at = %s WHERE game_id = %s AND market = %s""",
            (result, None if close is None else round(close, 4), *got, now, r["game_id"], kind),
        )
        n += 1
    return n


def _mean_se(xs: list[float]) -> str:
    m = sum(xs) / len(xs)
    if len(xs) < 2:
        return f"{m:+.4f}"
    return f"{m:+.4f} (se {sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1) / len(xs)):.4f})"


def summary(conn: psycopg.Connection, season_id: int) -> list[str]:
    """Return and closing value per bet, and on every game the model against the market."""
    by: dict[str, list[dict]] = defaultdict(list)
    for r in conn.execute(
        """SELECT * FROM model.paper_bet
            WHERE season_id = %s AND outcome IS NOT NULL AND outcome <> 'void'""",
        (season_id,),
    ).fetchall():
        by[r["market"]].append(r)
    lines = []
    for kind in KINDS:
        rows = by[kind]
        bets = [r for r in rows if r["bet"]]
        if not rows:
            continue
        line = f"{kind}: {len(rows)} games, {len(bets)} bets"
        if bets:
            line += f", return per bet {_mean_se([float(r['profit']) for r in bets])}"
            line += f", at the best price {_mean_se([float(r['profit_best']) for r in bets])}"
        beat = [
            expected_return(
                float(r["p_close"]) if r["bet"] == "a" else 1.0 - float(r["p_close"]),
                float(r["p_push"]),
                float(r[f"price_{r['bet']}"]),
            )
            for r in bets
            if r["p_close"] is not None
        ]
        if beat:
            line += f", return by the closing odds {_mean_se(beat)} n={len(beat)}"
        diff = [
            ln(q if r["outcome"] == "a" else 1.0 - q) - ln(p if r["outcome"] == "a" else 1.0 - p)
            for r in rows
            if r["outcome"] != "push"
            for p, q in [(float(r["p_model"]), float(r["p_market"]))]
        ]
        if diff:
            line += f", log loss model - market {_mean_se(diff)}"
        lines.append(line)
    return lines


def run(conn: psycopg.Connection, season_id: int, now: datetime | None = None) -> dict[str, int]:
    now = now or datetime.now(UTC)
    model = load_model()
    settled = settle(conn, model, now)
    seen, bets = decide(conn, model, now)
    conn.commit()
    out = {"settled": settled, "markets": seen, "bets": bets}
    log.info("paper bets: %s", out)
    for line in summary(conn, season_id):
        log.info("%s", line)
    return out
