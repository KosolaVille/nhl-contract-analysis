"""Bookmaker odds of the coming NHL games from The Odds API (nhl-ingest odds).

Collected for the coming betting model; no bets are placed. The free plan has 500 credits a
month. Two kinds of call:
- winner and total goals of every game: 2 credits, at most three times a day. Once in the
  morning and just before the two starts that cover the most games, for the closing odds.
- players' shots on goal: 1 credit a game, once, an hour before its start.
At most 3 x 2 x 31 = 186 credits a month for the first and at most 250 for the second.
Terms: storing, showing and modelling are allowed, passing the data on is not
(the-odds-api.com/terms-and-conditions.html, read 2026-12-25).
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
MARKETS = {"h2h": "winner", "totals": "total"}
CREDITS_PER_CALL = len(MARKETS)
PLAYER_MARKETS = {"player_shots_on_goal": "shots"}

MORNING = time(9, 0)  # UTC, after deploy/morning.sh has made the day's forecasts
MORNING_ENDS = time(15, 0)
MORNING_TRIES = 2  # a second one if the first failed; both count toward the day's calls
CLOSINGS = 2  # calls just before games, a day
LEAD = timedelta(minutes=10)
COVERS = timedelta(minutes=35)  # later starts the same call still counts for
# When the players' odds of a game are asked, before its start; the later ones only if the
# earlier brought nothing.
PLAYER_LEADS = (timedelta(minutes=60), timedelta(minutes=40), timedelta(minutes=20))
MOVED = timedelta(hours=12)  # an older call was for the game's earlier date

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
    market: str  # winner or total
    point: float  # 0 or the goal line
    price_a: float  # home or over
    price_b: float  # away or under


@dataclass(frozen=True)
class PlayerQuote:
    book: str
    market: str
    player: str  # as the bookmaker writes it
    point: float
    over: float | None
    under: float | None


@dataclass(frozen=True)
class Event:
    id: str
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
    if min(prices) < 1.01 or pa != pb:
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
        out.append(Event(e.get("id") or "", h, a, start, tuple(quotes.values())))
    return out


def parse_player_odds(payload: dict[str, Any]) -> list[PlayerQuote]:
    """One game's answer. A side is None when the book offers only the other."""
    sides: dict[tuple, dict[str, float]] = {}
    for book in payload.get("bookmakers") or []:
        for m in book.get("markets") or []:
            market = PLAYER_MARKETS.get(m.get("key"))
            if market is None:
                continue
            for o in m.get("outcomes") or []:
                try:
                    side, price, point = o["name"], float(o["price"]), float(o["point"])
                    player = o["description"].strip()
                except (KeyError, TypeError, ValueError, AttributeError):
                    continue
                if side in ("Over", "Under") and price >= 1.01 and player:
                    sides.setdefault((book["key"], market, player, point), {})[side] = price
    return [PlayerQuote(*key, p.get("Over"), p.get("Under")) for key, p in sides.items()]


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


def player_odds_due(now: datetime, start: datetime, tries: int) -> bool:
    """`tries`: calls so far that brought nothing."""
    return now < start and sum(now >= start - lead for lead in PLAYER_LEADS) > tries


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
        return self._get("/odds", regions="eu", markets=",".join(MARKETS), oddsFormat="decimal")

    def events(self) -> list[dict[str, Any]]:
        """The coming games with their ids, without odds. Costs nothing."""
        return self._get("/events")[0]

    def player_odds(self, event_id: str) -> tuple[dict[str, Any], int | None]:
        """Mostly American books offer these, hence the other region."""
        return self._get(
            f"/events/{event_id}/odds",
            regions="us",
            markets=",".join(PLAYER_MARKETS),
            oddsFormat="decimal",
        )

    def _get(self, path: str, **params: str) -> tuple[Any, int | None]:
        problem = None
        try:
            r = self._http.get(
                f"/v4/sports/{SPORT}{path}",
                params={"apiKey": self._key, "dateFormat": "iso"} | params,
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
                WHERE game_type IN (2, 3) AND start_time_utc >= %s AND start_time_utc < %s""",
            (opened, opened + timedelta(days=1)),
        ).fetchall()
    ]


def match_events(
    conn: psycopg.Connection, events: Iterable[Event], at: datetime
) -> dict[int, Event]:
    """Our game id -> event, for the games that have not started at `at`."""
    matched = {}
    for e in events:
        if e.start <= at:
            continue
        # The same teams meet again on another day, so the start time has to agree too.
        row = conn.execute(
            """SELECT game_id FROM core.game
                WHERE game_type IN (2, 3) AND home_team = %(h)s AND away_team = %(a)s
                  AND start_time_utc > %(at)s
                  AND start_time_utc BETWEEN %(s)s - interval '12 hours'
                                         AND %(s)s + interval '12 hours'
                ORDER BY abs(extract(epoch FROM start_time_utc - %(s)s)) LIMIT 1""",
            {"h": e.home, "a": e.away, "s": e.start, "at": at},
        ).fetchone()
        if row is not None:
            matched[row["game_id"]] = e
    return matched


def save_events(
    conn: psycopg.Connection, events: Iterable[Event], at: datetime, credits_left: int | None
) -> int:
    """Odds of games that have not started, from the call at `at`. Returns the games matched."""
    matched = match_events(conn, events, at)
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


def run_game_odds(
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


def run_player_odds(
    conn: psycopg.Connection, client: OddsClient, now: datetime | None = None
) -> int:
    """Players' odds of the games about to start. Returns the games asked about."""
    now = now or datetime.now(UTC)
    conn.execute(
        """DELETE FROM core.player_odds_fetch f USING core.game g
            WHERE g.game_id = f.game_id AND g.start_time_utc > %s
              AND f.fetched_at < g.start_time_utc - %s""",
        (now, MOVED),
    )
    conn.commit()
    due = [
        r["game_id"]
        for r in conn.execute(
            """SELECT g.game_id, g.start_time_utc, coalesce(f.tries, 0) AS tries
                 FROM core.game g LEFT JOIN core.player_odds_fetch f USING (game_id)
                WHERE g.game_type IN (2, 3) AND g.start_time_utc > %s AND g.start_time_utc <= %s
                  AND f.answered IS NOT TRUE
                ORDER BY g.game_id""",
            (now, now + max(PLAYER_LEADS)),
        ).fetchall()
        if player_odds_due(now, r["start_time_utc"], r["tries"])
    ]
    if not due:
        return 0
    events = match_events(conn, parse_odds(client.events()), now)
    failed = []
    for game_id in due:
        try:
            _ask_players(conn, client, game_id, events.get(game_id), now)
        except Exception as e:  # the other games still get their call
            conn.rollback()
            log.error("player odds: game %s: %s: %s", game_id, type(e).__name__, e)
            failed.append(game_id)
    if failed:
        raise OddsError(f"player odds failed for {failed}")
    return len(due)


def _ask_players(
    conn: psycopg.Connection, client: OddsClient, game_id: int, event: Event | None, now: datetime
) -> None:
    # Saved first, as above. A game missing from the list uses a try but no credit.
    conn.execute(
        """INSERT INTO core.player_odds_fetch (game_id, fetched_at) VALUES (%s, %s)
           ON CONFLICT (game_id) DO UPDATE
              SET tries = player_odds_fetch.tries + 1, fetched_at = excluded.fetched_at""",
        (game_id, now),
    )
    conn.commit()
    if event is None:
        log.warning("player odds: game %s is not in the list of coming games", game_id)
        return
    payload, left = client.player_odds(event.id)
    # An empty answer is free and asked again. One with bookmakers in it has been paid for, so
    # it is not, even if nothing below can be read or saved.
    paid = bool(payload.get("bookmakers"))
    conn.execute(
        "UPDATE core.player_odds_fetch SET answered = %s, credits_left = %s WHERE game_id = %s",
        (paid, left, game_id),
    )
    conn.commit()
    try:
        quotes = parse_player_odds(payload)
        if paid and not quotes:
            raise OddsError("no line could be read")
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO core.player_odds (game_id, book, market, player_name, point,
                       price_over, price_under) VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                [(game_id, q.book, q.market, q.player, q.point, q.over, q.under) for q in quotes],
            )
        conn.commit()
    except Exception:
        log.error("player odds: game %s: lost this answer: %s", game_id, str(payload)[:1500])
        raise
    log.info("player odds: game %s, %d lines, credits left %s", game_id, len(quotes), left)


def run_odds(
    conn: psycopg.Connection, client: OddsClient, now: datetime | None = None, force: bool = False
) -> bool:
    """Everything that is due. A failure of the first kind does not cost the players' odds."""
    try:
        games = run_game_odds(conn, client, now, force)
    finally:
        conn.rollback()  # everything worth keeping is committed
        players = run_player_odds(conn, client, now)
    return games or players > 0
