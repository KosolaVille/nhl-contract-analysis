"""Bookmaker odds of the coming NHL games from The Odds API (nhl-ingest odds).

Used only for paper bets: no real bets are placed. The free plan has 500 credits a month and
one call costs 3 (three markets, one region), so there are at most five calls a day: one in
the morning, when the bets are decided, and four just before the starts that cover the most
games, for the closing odds. Terms: storing, showing and modelling are allowed, passing the
data on is not (the-odds-api.com/terms-and-conditions.html, read 2026-12-25).
"""

from __future__ import annotations

import logging
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any

import httpx
import psycopg

log = logging.getLogger("nhl.ingest.odds")

SPORT = "icehockey_nhl"
MARKETS = {"h2h": "winner", "spreads": "puck_line", "totals": "total"}
CREDITS_PER_CALL = len(MARKETS)

MORNING = time(9, 0)  # UTC, after deploy/morning.sh has made the day's forecasts
MORNING_ENDS = time(15, 0)
MORNING_TRIES = 2  # a second one if the first failed; both count toward the day's calls
CLOSINGS = 4  # calls just before games, a day
LEAD = timedelta(minutes=10)
COVERS = timedelta(minutes=35)  # later starts the same call still counts for

NICKNAMES = {
    "ducks": "ANA", "bruins": "BOS", "sabres": "BUF", "flames": "CGY", "hurricanes": "CAR",
    "blackhawks": "CHI", "avalanche": "COL", "bluejackets": "CBJ", "stars": "DAL",
    "redwings": "DET", "oilers": "EDM", "panthers": "FLA", "losangeleskings": "LAK",
    "wild": "MIN", "canadiens": "MTL", "predators": "NSH", "devils": "NJD",
    "islanders": "NYI", "rangers": "NYR", "senators": "OTT", "flyers": "PHI",
    "penguins": "PIT", "sharks": "SJS", "kraken": "SEA", "blues": "STL", "lightning": "TBL",
    "mapleleafs": "TOR", "canucks": "VAN", "goldenknights": "VGK", "capitals": "WSH",
    "jets": "WPG", "mammoth": "UTA", "utahhockeyclub": "UTA",
}  # fmt: skip


def team_abbrev(name: str) -> str | None:
    """'Montréal Canadiens' -> 'MTL'."""
    plain = unicodedata.normalize("NFKD", name).lower()
    letters = "".join(c for c in plain if "a" <= c <= "z")
    return next((a for nick, a in NICKNAMES.items() if letters.endswith(nick)), None)


@dataclass(frozen=True)
class Quote:
    book: str
    market: str  # winner, puck_line or total
    point: float  # 0, the home team's handicap, or the goal line
    price_a: float  # home or over
    price_b: float  # away or under


@dataclass(frozen=True)
class Event:
    home: str
    away: str
    start: datetime
    quotes: tuple[Quote, ...]


def _quote(book: str, key: str, outcomes: Sequence[dict], home: str, away: str) -> Quote | None:
    """None for what is not a plain two-way bet, such as a winner market with a draw."""
    if len(outcomes) != 2:
        return None
    by = {o.get("name"): o for o in outcomes}
    a, b = by.get("Over" if key == "totals" else home), by.get("Under" if key == "totals" else away)
    if a is None or b is None:
        return None
    try:
        prices = float(a["price"]), float(b["price"])
        pa, pb = (0.0, 0.0) if key == "h2h" else (float(a["point"]), float(b["point"]))
    except (KeyError, TypeError, ValueError):
        return None
    if min(prices) < 1.01 or (pa != pb if key == "totals" else pa != -pb):
        return None
    return Quote(book, MARKETS[key], pa, *prices)


def parse_odds(payload: list[dict[str, Any]]) -> list[Event]:
    out = []
    for e in payload:
        home, away = e.get("home_team") or "", e.get("away_team") or ""
        h, a = team_abbrev(home), team_abbrev(away)
        if h is None or a is None:
            log.warning("unknown team in the odds: %s - %s", away, home)
            continue
        quotes = {}
        for book in e.get("bookmakers") or []:
            for m in book.get("markets") or []:
                if m.get("key") not in MARKETS:
                    continue
                q = _quote(book["key"], m["key"], m.get("outcomes") or [], home, away)
                if q is not None:
                    quotes[q.book, q.market, q.point] = q
        start = datetime.fromisoformat(e["commence_time"])
        out.append(Event(h, a, start, tuple(quotes.values())))
    return out


# ------------------------------------------------------------------ when to ask
def day_start(now: datetime) -> datetime:
    """A betting day runs from the morning call to the next one."""
    start = datetime.combine(now.date(), MORNING, UTC)
    return start if now >= start else start - timedelta(days=1)


def closing_times(starts: Iterable[datetime]) -> list[datetime]:
    """The start times to ask just before, so that the most games get their closing odds."""
    left = sorted(starts)
    chosen: list[datetime] = []
    while left and len(chosen) < CLOSINGS:
        # On a tie the earliest.
        best = max(sorted(set(left)), key=lambda t: sum(t <= s <= t + COVERS for s in left))
        chosen.append(best)
        left = [s for s in left if not best <= s <= best + COVERS]
    return sorted(chosen)


def is_due(now: datetime, starts: Sequence[datetime], calls: Mapping[datetime, bool]) -> bool:
    """`starts`: the games of the betting day. `calls`: earlier ones, and whether they worked."""
    if not starts:
        return False
    opened = day_start(now)
    today = {at: ok for at, ok in calls.items() if at >= opened}
    if len(today) > CLOSINGS:
        return False
    if any(t - LEAD <= now < t and not any(f >= t - LEAD for f in today)
           for t in closing_times(starts)):  # fmt: skip
        return True
    morning_ends = datetime.combine(opened.date(), MORNING_ENDS, UTC)
    tried = len(today) >= MORNING_TRIES or any(today.values())
    return not tried and now < morning_ends and now < max(starts)


# ------------------------------------------------------------------ the call
class OddsError(Exception):
    pass


class OddsClient:
    def __init__(self, base_url: str, api_key: str, http: httpx.Client | None = None):
        # The key travels in the address, and httpx writes addresses to the log.
        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpcore").setLevel(logging.WARNING)
        self._key = api_key
        self._http = http or httpx.Client(base_url=base_url, timeout=30.0)

    def upcoming(self) -> tuple[list[dict[str, Any]], int | None]:
        """The answer and the credits left. Not retried here: `is_due` counts every call."""
        problem = None
        try:
            r = self._http.get(
                f"/v4/sports/{SPORT}/odds",
                params={
                    "apiKey": self._key,
                    "regions": "eu",
                    "markets": ",".join(MARKETS),
                    "oddsFormat": "decimal",
                    "dateFormat": "iso",
                },
            )
        except httpx.HTTPError as e:
            problem = type(e).__name__
        else:
            if r.status_code != 200:
                problem = f"HTTP {r.status_code}"
        if problem:  # raised here, so that no message or cause holds the address
            raise OddsError(f"The Odds API: {problem}")
        left = r.headers.get("x-requests-remaining")
        return r.json(), int(float(left)) if left else None

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> OddsClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


# ------------------------------------------------------------------ database
def _starts(conn: psycopg.Connection, now: datetime) -> list[datetime]:
    opened = day_start(now)
    return [
        r["start_time_utc"]
        for r in conn.execute(
            """SELECT start_time_utc FROM core.game
                WHERE game_type = 2 AND start_time_utc >= %s AND start_time_utc < %s""",
            (opened, opened + timedelta(days=1)),
        ).fetchall()
    ]


def save_events(
    conn: psycopg.Connection, events: Iterable[Event], at: datetime, credits_left: int | None
) -> int:
    """Odds of games that have not started, from the call at `at`. Returns the games matched."""
    matched = {}
    for e in events:
        if e.start <= at:
            continue
        # The same teams meet again on another day, so the start time has to agree too.
        row = conn.execute(
            """SELECT game_id FROM core.game
                WHERE game_type = 2 AND home_team = %(h)s AND away_team = %(a)s
                  AND start_time_utc > %(at)s
                  AND start_time_utc BETWEEN %(s)s - interval '12 hours'
                                         AND %(s)s + interval '12 hours'
                ORDER BY abs(extract(epoch FROM start_time_utc - %(s)s)) LIMIT 1""",
            {"h": e.home, "a": e.away, "s": e.start, "at": at},
        ).fetchone()
        if row is not None:
            matched[row["game_id"]] = e
    conn.execute(
        "UPDATE core.odds_fetch SET ok = true, games = %s, credits_left = %s WHERE fetched_at = %s",
        (len(matched), credits_left, at),
    )
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO core.game_odds (game_id, fetched_at, book, market, point,
                   price_a, price_b) VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            [
                (gid, at, q.book, q.market, q.point, q.price_a, q.price_b)
                for gid, e in matched.items()
                for q in e.quotes
            ],
        )
    conn.commit()
    return len(matched)


def run_odds(
    conn: psycopg.Connection, client: OddsClient, now: datetime | None = None, force: bool = False
) -> bool:
    """Ask for the odds if it is time. True when new odds were saved."""
    now = now or datetime.now(UTC)
    calls = {
        r["fetched_at"]: r["ok"]
        for r in conn.execute(
            "SELECT fetched_at, ok FROM core.odds_fetch WHERE fetched_at >= %s", (day_start(now),)
        ).fetchall()
    }
    if not force and not is_due(now, _starts(conn, now), calls):
        return False
    # Saved first: if anything below fails, the call still counts toward the day's limit.
    conn.execute("INSERT INTO core.odds_fetch (fetched_at) VALUES (%s)", (now,))
    conn.commit()
    payload, left = client.upcoming()
    games = save_events(conn, parse_odds(payload), now, left)
    log.info("odds: %d games in the answer, %d matched, credits left %s", len(payload), games, left)
    return True
