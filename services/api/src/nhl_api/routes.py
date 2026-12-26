import math
import re
import unicodedata
from datetime import UTC, date, datetime
from decimal import Decimal
from time import monotonic
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response

from nhl_api import lineups, movers, paid_off, quiz, schemas, share, trade_board, trade_price
from nhl_api.db import get_conn

router = APIRouter(prefix="/api/v1")
Conn = Annotated[psycopg.Connection, Depends(get_conn)]

PLAYER_SUMMARY_COLS = """
    p.player_id, p.first_name, p.last_name, p.position, trim(p.current_team_abbrev) AS current_team_abbrev,
    p.birth_date, p.headshot_url
"""


# Letters that are not an accented form of a plain one.
_LETTERS = str.maketrans("ØøŁłĐđ", "OoLlDd")


def name_words(text: str) -> list[str]:
    """The words of a name search: "O'Reilly Ryan" -> ["oreilly", "ryan"], "Stützle" -> ["stutzle"]."""
    plain = unicodedata.normalize("NFD", text.translate(_LETTERS)).lower()
    return re.sub(r"[^a-z0-9 ]", "", re.sub(r"[\s-]+", " ", plain)).split()


# The same folding in SQL, for the names in the database.
PLAIN_NAME = """regexp_replace(
    replace(lower(normalize(
        translate(p.first_name || ' ' || p.last_name, 'ØøŁłĐđ', 'OoLlDd'), NFD)), '-', ' '),
    '[^a-z0-9 ]', '', 'g')"""


@router.get("/teams", response_model=list[schemas.Team], tags=["teams"])
def list_teams(conn: Conn):
    return conn.execute(
        """
        SELECT trim(team_abbrev) AS team_abbrev, nhl_team_id, name, common_name,
               conference, division, logo_url
          FROM core.team WHERE conference IS NOT NULL ORDER BY name
        """
    ).fetchall()


@router.get("/teams/{abbrev}/roster", response_model=list[schemas.RosterPlayer], tags=["teams"])
def team_roster(conn: Conn, abbrev: str, season_id: int | None = None):
    season_id = season_id or _current_season(conn)
    return conn.execute(
        f"""
        SELECT {PLAYER_SUMMARY_COLS}, r.sweater_number, r.last_seen_at
          FROM core.roster_entry r
          JOIN core.player p USING (player_id)
         WHERE r.team_abbrev = %s AND r.season_id = %s
           AND r.last_seen_at >= (SELECT max(last_seen_at) - interval '1 day'
                                    FROM core.roster_entry
                                   WHERE team_abbrev = %s AND season_id = %s)
         ORDER BY p.position, p.last_name
        """,
        (abbrev.upper(), season_id, abbrev.upper(), season_id),
    ).fetchall()


@router.get("/standings", response_model=list[schemas.Standing], tags=["teams"])
def standings(conn: Conn):
    return conn.execute(
        """
        SELECT s.snapshot_date, trim(s.team_abbrev) AS team_abbrev, t.name, t.conference,
               t.division, s.games_played, s.wins, s.losses, s.ot_losses, s.points,
               s.goals_for, s.goals_against
          FROM core.team_standing s
          JOIN core.team t USING (team_abbrev)
         WHERE s.snapshot_date = (SELECT max(snapshot_date) FROM core.team_standing)
         ORDER BY s.points DESC, s.games_played ASC
        """
    ).fetchall()


@router.get("/players", response_model=list[schemas.PlayerSummary], tags=["players"])
def search_players(
    conn: Conn,
    q: Annotated[str | None, Query(description="Name search")] = None,
    team: str | None = None,
    position: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    words = name_words(q) if q is not None else None
    if q and not words:
        return []  # only punctuation, or letters no name here has
    return conn.execute(
        f"""
        SELECT {PLAYER_SUMMARY_COLS}
          FROM core.player p
         WHERE (%(words)s::text[] IS NULL OR {PLAIN_NAME} LIKE ALL (%(words)s::text[]))
           AND (%(team)s::text IS NULL OR p.current_team_abbrev = %(team)s)
           AND (%(pos)s::text IS NULL OR p.position = %(pos)s)
         ORDER BY p.last_name, p.first_name
         LIMIT %(limit)s OFFSET %(offset)s
        """,
        {
            "words": [f"%{w}%" for w in words] if words else None,
            "team": team.upper() if team else None,
            "pos": position.upper() if position else None,
            "limit": limit,
            "offset": offset,
        },
    ).fetchall()


@router.get("/players/{player_id}", response_model=schemas.Player, tags=["players"])
def get_player(conn: Conn, player_id: int):
    row = conn.execute(
        f"""
        SELECT {PLAYER_SUMMARY_COLS}, p.birth_city, p.birth_country, p.shoots_catches,
               p.height_cm, p.weight_kg, p.is_active, p.updated_at
          FROM core.player p WHERE p.player_id = %s
        """,
        (player_id,),
    ).fetchone()
    if not row:
        raise HTTPException(404, "player not found")
    return row


@router.get("/players/{player_id}/stats", response_model=schemas.PlayerStats, tags=["players"])
def player_stats(conn: Conn, player_id: int, nhl_only: bool = True):
    league_filter = "AND league = 'NHL'" if nhl_only else ""
    skater = conn.execute(
        f"""
        SELECT season_id, game_type, league, team_name, games_played, goals, assists, points,
               plus_minus, shots, toi_per_game_sec,
               round(points::numeric * 3600 / nullif(games_played * toi_per_game_sec, 0), 3)
                   AS points_per_60
          FROM core.skater_season_stats
         WHERE player_id = %s {league_filter}
         ORDER BY season_id, game_type, sequence
        """,
        (player_id,),
    ).fetchall()
    goalie = conn.execute(
        f"""
        SELECT season_id, game_type, league, team_name, games_played, wins, losses, ot_losses,
               goals_against_avg, save_pct, shutouts
          FROM core.goalie_season_stats
         WHERE player_id = %s {league_filter}
         ORDER BY season_id, game_type, sequence
        """,
        (player_id,),
    ).fetchall()
    if not skater and not goalie and not _player_exists(conn, player_id):
        raise HTTPException(404, "player not found")
    return {"player_id": player_id, "skater": skater, "goalie": goalie}


@router.get(
    "/players/{player_id}/contracts", response_model=list[schemas.Contract], tags=["contracts"]
)
def player_contracts(conn: Conn, player_id: int):
    return conn.execute(
        """
        SELECT contract_id, player_id, trim(signing_team_abbrev) AS signing_team_abbrev,
               start_season, length_years, cap_hit, cap_hit_pct, signing_status, expiry_status,
               has_nmc, has_ntc, status
          FROM contracts.v_contract_cap_pct
         WHERE player_id = %s
         ORDER BY start_season
        """,
        (player_id,),
    ).fetchall()


# The next contract already signed after the queried season, joined to a player `p`.
EXTENSION_JOIN = """
      LEFT JOIN LATERAL (
        SELECT json_build_object(
                 'start_season', e.start_season, 'length_years', e.length_years,
                 'end_season', (e.start_season / 10000 + e.length_years - 1) * 10000
                                 + (e.start_season / 10000 + e.length_years),
                 'cap_hit', e.cap_hit, 'expiry_status', e.expiry_status) AS extension
          FROM contracts.contract e
         WHERE e.player_id = p.player_id AND e.status = 'active'
           AND lower(e.years) > %(season_id)s / 10000
         ORDER BY e.start_season
         LIMIT 1
      ) ext ON true
"""

CURRENT_CONTRACT_SQL = f"""
    SELECT c.contract_id, c.player_id, p.first_name, p.last_name, p.position,
           trim(p.current_team_abbrev) AS team_abbrev,
           trim(c.signing_team_abbrev) AS signing_team_abbrev,
           c.start_season, c.length_years,
           (c.start_season / 10000 + c.length_years - 1) * 10000
             + (c.start_season / 10000 + c.length_years) AS end_season,
           c.cap_hit, c.cap_hit_pct AS cap_hit_pct_at_signing,
           round(c.cap_hit / now_s.salary_cap_upper * 100, 3) AS cap_hit_pct_now,
           c.signing_status, c.expiry_status, c.has_nmc, c.has_ntc, c.clause_notes,
           ext.extension
      FROM contracts.v_contract_cap_pct c
      JOIN core.player p USING (player_id)
      LEFT JOIN core.season now_s ON now_s.season_id = %(season_id)s
      {EXTENSION_JOIN}
     WHERE c.status = 'active'
       AND c.years @> (%(season_id)s / 10000)
"""


@router.get(
    "/players/{player_id}/season-rates",
    response_model=list[schemas.SeasonRates],
    tags=["players"],
)
def player_season_rates(conn: Conn, player_id: int):
    """Regular-season rates by strength (NHL stats) and 5v5 shot shares (MoneyPuck.com)."""
    return conn.execute(
        """
        SELECT r.season_id, r.team_abbrevs, r.games_played, s.goals, s.assists, s.points,
               s.ev_points, s.pp_points, r.ev_points_per_60, r.pp_points_per_60,
               r.ev_toi_per_game_sec, r.pp_toi_per_game_sec, r.sh_toi_per_game_sec,
               r.corsi_pct_5v5, r.fenwick_pct_5v5, r.xgoals_pct_5v5
          FROM core.v_skater_season_rates r
          JOIN core.nhl_skater_season s
            ON s.player_id = r.player_id AND s.season_id = r.season_id AND s.game_type = 2
         WHERE r.player_id = %s
         ORDER BY r.season_id
        """,
        (player_id,),
    ).fetchall()


@router.get(
    "/players/{player_id}/seasons",
    response_model=list[schemas.PlayerSeason],
    tags=["players"],
)
def player_seasons(conn: Conn, player_id: int):
    """NHL regular seasons for the season chart: stints merged, the model's GAR and the
    cap hit of the contract in force that season (expired deals included)."""
    current = conn.execute("SELECT max(season_id) AS s FROM core.roster_entry").fetchone()
    rows = conn.execute(
        """
        WITH s AS (
            SELECT season_id,
                   array_agg(team_name ORDER BY sequence) AS team_list,
                   sum(games_played)::int AS games_played, sum(goals)::int AS goals,
                   sum(assists)::int AS assists, sum(points)::int AS points,
                   round(sum(games_played * toi_per_game_sec)::numeric
                         / nullif(sum(games_played) FILTER (WHERE toi_per_game_sec IS NOT NULL),
                                  0), 1) AS toi_per_game_sec
              FROM core.skater_season_stats
             WHERE player_id = %(pid)s AND league = 'NHL' AND game_type = 2
             GROUP BY season_id
        )
        SELECT s.season_id, s.team_list, s.games_played, s.goals, s.assists, s.points, s.toi_per_game_sec, g.gar,
               (SELECT max(c.cap_hit) FROM contracts.contract c
                 WHERE c.player_id = %(pid)s AND c.status <> 'voided'
                   AND c.years @> (s.season_id / 10000)) AS cap_hit
          FROM s
          LEFT JOIN model.skater_gar g ON g.player_id = %(pid)s AND g.season_id = s.season_id
         ORDER BY s.season_id
        """,
        {"pid": player_id},
    ).fetchall()
    if not rows and not _player_exists(conn, player_id):
        raise HTTPException(404, "player not found")
    now = current["s"] if current else None
    return [
        r
        | {
            # Teams in the order he played for them, each once.
            "teams": ", ".join(dict.fromkeys(t for t in r.pop("team_list") if t)) or None,
            "in_progress": r["season_id"] == now,
        }
        for r in rows
    ]


# Seasons past the last announced cap grow by this much a year (the model's default
# "Official + 5 %" scenario).
CAP_GROWTH = 0.05


def _season_after(season_id: int, n: int = 1) -> int:
    first = season_id // 10000 + n
    return first * 10000 + first + 1


def _cap_path(conn: psycopg.Connection, seasons: list[int]) -> list[tuple[Decimal | None, bool]]:
    """(upper limit, projected?) per season: announced caps as they are, later seasons
    grown from the last announced one."""
    known = {
        r["season_id"]: r["salary_cap_upper"]
        for r in conn.execute(
            "SELECT season_id, salary_cap_upper FROM core.season WHERE salary_cap_upper IS NOT NULL"
        ).fetchall()
    }
    out: list[tuple[Decimal | None, bool]] = []
    last = max((s for s in known if s <= seasons[0]), default=None)
    for s in seasons:
        if s in known:
            out.append((known[s], False))
            last = s
        elif last is not None:
            years = s // 10000 - last // 10000
            out.append((round(known[last] * (1 + Decimal(str(CAP_GROWTH))) ** years, 0), True))
        else:
            out.append((None, True))
    return out


@router.get("/teams/{abbrev}/cap-outlook", response_model=schemas.CapOutlook, tags=["contracts"])
def team_cap_outlook(conn: Conn, abbrev: str, years: int = Query(5, ge=1, le=8)):
    """Committed cap hits for this season and the next ones, per player on the team now
    (approved contracts, signed extensions included), with each season's cap space and
    how many deals end that season as UFA or RFA."""
    team = abbrev.upper()
    if not conn.execute("SELECT 1 FROM core.team WHERE team_abbrev = %s", (team,)).fetchone():
        raise HTTPException(404, "team not found")
    first = _current_season(conn)
    seasons = [_season_after(first, i) for i in range(years)]
    y0 = first // 10000
    contracts = conn.execute(
        """
        SELECT c.player_id, p.first_name, p.last_name, p.position, p.headshot_url,
               c.start_season, c.length_years, c.cap_hit, c.signing_status, c.expiry_status,
               c.has_nmc, c.has_ntc
          FROM contracts.contract c
          JOIN core.player p USING (player_id)
         WHERE c.status = 'active' AND p.current_team_abbrev = %(team)s
           AND upper(c.years) > %(y0)s AND lower(c.years) < %(y1)s
         ORDER BY c.player_id, c.start_season
        """,
        {"team": team, "y0": y0, "y1": y0 + years},
    ).fetchall()
    players: dict[int, dict] = {}
    expiring = {s: {"UFA": 0, "RFA": 0} for s in seasons}
    for c in contracts:
        start = c["start_season"] // 10000
        end = start + c["length_years"] - 1
        row = players.setdefault(
            c["player_id"],
            {k: c[k] for k in ("player_id", "first_name", "last_name", "position", "headshot_url")}
            | {"cap_hits": [None] * years},
        )
        for i in range(years):
            if start <= y0 + i <= end:
                row["cap_hits"][i] = c["cap_hit"]
        # Rows are in start order, so the last deal sets when the player is next free.
        row |= {
            "end_season": end * 10000 + end + 1,
            "expiry_status": c["expiry_status"],
            "signing_status": c["signing_status"],
            "has_nmc": c["has_nmc"],
            "has_ntc": c["has_ntc"],
        }
    for row in players.values():
        if row["end_season"] in expiring and row["expiry_status"]:
            expiring[row["end_season"]][row["expiry_status"]] += 1
    caps = _cap_path(conn, seasons)
    out_seasons = []
    for i, (s, (upper, projected)) in enumerate(zip(seasons, caps, strict=True)):
        hits = [r["cap_hits"][i] for r in players.values() if r["cap_hits"][i] is not None]
        committed = sum(hits, start=Decimal(0))
        out_seasons.append(
            {
                "season_id": s,
                "salary_cap_upper": upper,
                "cap_projected": projected,
                "committed": committed,
                "space": (upper - committed) if upper is not None else None,
                "n_contracts": len(hits),
                "expiring_ufa": expiring[s]["UFA"],
                "expiring_rfa": expiring[s]["RFA"],
            }
        )
    ordered = sorted(
        players.values(),
        key=lambda r: (-(r["cap_hits"][0] or 0), -max(h or 0 for h in r["cap_hits"])),
    )
    return {
        "team_abbrev": team,
        "cap_growth": CAP_GROWTH,
        "seasons": out_seasons,
        "players": ordered,
    }


@router.get("/teams/{abbrev}/cap", response_model=schemas.TeamCap, tags=["contracts"])
def team_cap(conn: Conn, abbrev: str, season_id: int | None = None):
    """Approved contracts covering the season for players currently on the team."""
    season_id = season_id or _current_season(conn)
    rows = conn.execute(
        CURRENT_CONTRACT_SQL + " AND p.current_team_abbrev = %(team)s ORDER BY c.cap_hit DESC",
        {"season_id": season_id, "team": abbrev.upper()},
    ).fetchall()
    cap = conn.execute(
        "SELECT salary_cap_upper FROM core.season WHERE season_id = %s", (season_id,)
    ).fetchone()
    upper = cap["salary_cap_upper"] if cap else None
    committed = sum((r["cap_hit"] for r in rows), start=0)
    return {
        "team_abbrev": abbrev.upper(),
        "season_id": season_id,
        "salary_cap_upper": upper,
        "committed": committed,
        "space": (upper - committed) if upper is not None else None,
        "contracts": rows,
    }


@router.get("/contracts", response_model=list[schemas.CurrentContract], tags=["contracts"])
def league_contracts(
    conn: Conn,
    season_id: int | None = None,
    position: str | None = Query(None, pattern="^(F|D|G)$"),
    include_elc: bool = False,
    limit: int = Query(25, ge=1, le=500),
):
    """League-wide approved contracts in force, highest cap hit first."""
    season_id = season_id or _current_season(conn)
    sql = CURRENT_CONTRACT_SQL
    params: dict = {"season_id": season_id, "limit": limit}
    if not include_elc:
        sql += " AND c.signing_status <> 'ELC'"
    if position == "F":
        sql += " AND p.position IN ('C', 'L', 'R')"
    elif position in ("D", "G"):
        sql += " AND p.position = %(pos)s"
        params["pos"] = position
    return conn.execute(sql + " ORDER BY c.cap_hit DESC LIMIT %(limit)s", params).fetchall()


VALUE_ORDER = {"best": "v.surplus DESC", "worst": "v.surplus ASC"}


@router.get("/values", response_model=list[schemas.ContractValueRow], tags=["model"])
def contract_values(
    conn: Conn,
    season_id: int | None = None,
    order: str = Query("best", pattern="^(best|worst)$"),
    position: str | None = Query(None, pattern="^(F|D|G)$"),
    team: str | None = Query(None, pattern="^[A-Za-z]{3}$"),
    category: str | None = Query(None, pattern="^(Bargain|Good value|Fair|Overpay|Dead money)$"),
    signing_status: str | None = Query(None, pattern="^(UFA|RFA|ELC)$"),
    include_elc: bool = False,
    limit: int = Query(25, ge=1, le=1000),
    view: str = Query("projection", pattern="^(projection|season|to_date|contract)$"),
):
    """Model valuations of approved contracts, by surplus (value - cap hit).

    view: "projection" (the model's full-season projection), "season" (this season's
    own play only; players who have played too little are left out), "to_date" (the
    seasons played under the contract, per season; contracts new this season left out)
    or "contract" (the whole contract, played seasons + projected rest, per season)."""
    season_id = season_id or _model_season(conn)
    source = (
        "model.contract_value"
        if view == "projection"
        else """(SELECT contract_id, season_id, player_id, cap_hit, value, value_low,
                        value_high, surplus, category, gar AS projected_gar
                   FROM model.contract_value_view WHERE view = %(view)s)"""
    )
    sql = f"""
        SELECT v.contract_id, v.player_id, p.first_name, p.last_name, p.position,
               CASE p.position WHEN 'D' THEN 'D' WHEN 'G' THEN 'G' ELSE 'F' END
                 AS position_group,
               trim(p.current_team_abbrev) AS team_abbrev, p.headshot_url,
               c.signing_status, c.start_season, c.length_years,
               (c.start_season / 10000 + c.length_years - 1) * 10000
                 + (c.start_season / 10000 + c.length_years) AS end_season,
               v.cap_hit, v.value, v.value_low, v.value_high, v.surplus, v.category,
               v.projected_gar, ext.extension
          FROM {source} v
          JOIN contracts.contract c USING (contract_id)
          JOIN core.player p ON p.player_id = v.player_id
          {EXTENSION_JOIN}
         WHERE v.season_id = %(season_id)s AND c.status = 'active'
    """
    params: dict = {"season_id": season_id, "limit": limit, "view": view}
    if not include_elc and signing_status != "ELC":
        sql += " AND c.signing_status <> 'ELC'"
    if position in ("D", "G"):
        sql += " AND p.position = %(position)s"
        params["position"] = position
    elif position == "F":
        sql += " AND p.position IN ('C', 'L', 'R')"
    if team:
        sql += " AND p.current_team_abbrev = %(team)s"
        params["team"] = team.upper()
    if category:
        sql += " AND v.category = %(category)s"
        params["category"] = category
    if signing_status:
        sql += " AND c.signing_status = %(status)s"
        params["status"] = signing_status
    sql += f" ORDER BY {VALUE_ORDER[order]}, v.contract_id LIMIT %(limit)s"
    return conn.execute(sql, params).fetchall()


@router.get("/players/{player_id}/value", response_model=schemas.PlayerValue, tags=["model"])
def player_value(conn: Conn, player_id: int, season_id: int | None = None):
    """The model's view of the player's contract in force: value card and break-even path."""
    player = conn.execute(
        "SELECT position FROM core.player WHERE player_id = %s", (player_id,)
    ).fetchone()
    if player is None:
        raise HTTPException(404, "player not found")
    season_id = season_id or _model_season(conn, required=False)
    goalie = player["position"] == "G"
    if season_id is None:
        return {"player_id": player_id, "season_id": None, "status": "no_history"}
    row = conn.execute(
        """
        SELECT v.*, c.signing_status
          FROM model.contract_value v
          JOIN contracts.contract c USING (contract_id)
         WHERE v.player_id = %s AND v.season_id = %s AND c.status = 'active'
         ORDER BY v.cap_hit DESC
         LIMIT 1
        """,
        (player_id, season_id),
    ).fetchone()
    if row is None:
        has_contract = conn.execute(
            """SELECT 1 FROM contracts.contract
                WHERE player_id = %s AND status = 'active' AND years @> (%s / 10000)""",
            (player_id, season_id),
        ).fetchone()
        status = "no_history" if has_contract else "no_contract"
        if goalie:
            # Goalie values are saved only when the goalie backtest passed.
            status = "goalie" if has_contract else "no_contract"
        return {"player_id": player_id, "season_id": season_id, "status": status}
    years = conn.execute(
        """
        SELECT year_season AS season_id, cap, breakeven_gar, expected_gar, required, expected
          FROM model.contract_breakeven
         WHERE contract_id = %s AND season_id = %s
         ORDER BY year_season
        """,
        (row["contract_id"], season_id),
    ).fetchall()
    gp = conn.execute(
        """SELECT games_played FROM core.nhl_skater_season
            WHERE player_id = %s AND season_id = %s AND game_type = 2""",
        (player_id, season_id),
    ).fetchone()
    # The season chart shows the raw GAR of this season; realized_gar evens out finishing
    # and penalty luck, so the card names both (Gemini QA 0002 #6).
    raw = (
        None
        if goalie or row["realized_gar"] is None
        else conn.execute(
            "SELECT gar FROM model.skater_gar WHERE player_id = %s AND season_id = %s",
            (player_id, season_id),
        ).fetchone()
    )
    views = {
        v["view"]: {**v, "factors": [tuple(f) for f in v["factors"]]}
        for v in conn.execute(
            """SELECT view, cap_hit, gar, gar_low, gar_high, value, value_low, value_high, surplus,
                      category, seasons, toi_sec, factors
                 FROM model.contract_value_view
                WHERE contract_id = %s AND season_id = %s""",
            (row["contract_id"], season_id),
        ).fetchall()
    }
    saving = row["rfa_saving"]
    return {
        "views": views,
        "games_played": gp["games_played"] if gp and row["realized_gar"] is not None else None,
        "realized_gar_raw": raw["gar"] if raw else None,
        **{k: row[k] for k in schemas.PlayerValue.model_fields if k in row},
        "status": "valued",
        "position_group": "G" if goalie else ("D" if player["position"] == "D" else "F"),
        "market_estimate": row["value"] - saving if saving is not None else row["value"],
        "factors": [tuple(f) for f in row["factors"]],
        "breakeven": years,
    }


# Likely, for the positions whose likely contract is shown; hidden ones sort last.
SHOWN_LIKELY = "CASE WHEN n.position_group = ANY(%(shown)s) THEN n.likely_aav END"
NEXT_ORDER = {
    "deserved": "n.deserved_aav DESC",
    "likely": f"{SHOWN_LIKELY} DESC NULLS LAST",
    "gap": f"(n.deserved_aav - {SHOWN_LIKELY}) DESC NULLS LAST",
    "overpay": f"(n.deserved_aav - {SHOWN_LIKELY}) ASC NULLS LAST",
}
NEXT_COLS = """
    n.player_id, p.first_name, p.last_name, p.position, n.position_group,
    trim(p.current_team_abbrev) AS team_abbrev, p.headshot_url, n.fa_status, n.age,
    c.cap_hit AS current_cap_hit, n.deserved_aav, n.deserved_term, n.likely_aav,
    n.likely_term, n.likely_cap_pct, n.likely_low, n.likely_high,
    n.likely_stay_aav, n.likely_stay_term, n.likely_new_aav, n.likely_new_term,
    n.likely_reported,
    n.extension IS NOT NULL AS extended,
    (n.goalie_basis ->> 'games')::int AS nhl_games
"""


def _next_test(conn: psycopg.Connection, season_id: int) -> dict | None:
    return conn.execute(
        "SELECT * FROM model.next_contract_test WHERE season_id = %s", (season_id,)
    ).fetchone()


def _likely_shown(conn: psycopg.Connection, season_id: int) -> set[str]:
    """Position groups whose likely contract passed its test. Goalies have their own."""
    test = _next_test(conn, season_id)
    goalies = conn.execute(
        "SELECT passed FROM model.next_contract_goalie_test WHERE season_id = %s", (season_id,)
    ).fetchone()
    return ({"F", "D"} if test and test["passed"] else set()) | (
        {"G"} if goalies and goalies["passed"] else set()
    )


def _next_season_id(conn: psycopg.Connection, season_id: int | None) -> int | None:
    if season_id:
        return season_id
    row = conn.execute("SELECT max(season_id) AS s FROM model.next_contract").fetchone()
    return row["s"] if row else None


def _likely(row: dict, show: bool) -> dict:
    """Likely is public only once it beats the market fit (Q7); else experimental."""
    if not show:
        row = {**row, **dict.fromkeys(k for k in row if k.startswith("likely_"))}
    gap = None
    if row["likely_aav"] is not None:
        gap = row["deserved_aav"] - row["likely_aav"]
    return {**row, "gap": gap}


@router.get("/next-contracts", response_model=list[schemas.NextContractRow], tags=["model"])
def next_contracts(
    conn: Conn,
    season_id: int | None = None,
    status: str | None = Query(None, pattern="^(RFA|UFA)$"),
    position: str | None = Query(None, pattern="^(F|D|G)$"),
    order: str = Query("deserved", pattern="^(deserved|likely|gap|overpay)$"),
    limit: int = Query(25, ge=1, le=200),
    experimental: bool = False,
):
    """Upcoming RFAs and UFAs: the contract each deserves and the one he will likely get.
    Players already extended are left out (Q8). The likely contract is shown only after
    it beats simpler guesses in the leave-one-out test, unless experimental."""
    season_id = _next_season_id(conn, season_id)
    if season_id is None:
        return []
    shown = {"F", "D", "G"} if experimental else _likely_shown(conn, season_id)
    sql = f"""
        SELECT {NEXT_COLS}
          FROM model.next_contract n
          JOIN core.player p USING (player_id)
          JOIN contracts.contract c USING (contract_id)
         WHERE n.season_id = %(season_id)s AND n.extension IS NULL
    """
    params: dict = {"season_id": season_id, "limit": limit, "shown": sorted(shown)}
    if status:
        sql += " AND n.fa_status = %(status)s"
        params["status"] = status
    if position:
        sql += " AND n.position_group = %(position)s"
        params["position"] = position
    if not shown:
        order = "deserved"
    sql += f" ORDER BY {NEXT_ORDER[order]}, n.deserved_aav DESC, n.player_id LIMIT %(limit)s"
    rows = conn.execute(sql, params).fetchall()
    return [_likely(r, r["position_group"] in shown) for r in rows]


@router.get("/next-contracts/test", response_model=schemas.NextContractTest | None, tags=["model"])
def next_contract_test(conn: Conn, season_id: int | None = None):
    """Q7: how well the comparables predict signed deals, against the market fit."""
    season_id = _next_season_id(conn, season_id)
    return _next_test(conn, season_id) if season_id else None


@router.get(
    "/players/{player_id}/next-contract",
    response_model=schemas.PlayerNextContract | None,
    tags=["model"],
)
def player_next_contract(
    conn: Conn, player_id: int, season_id: int | None = None, experimental: bool = False
):
    """The player's next contract, if his contract ends after the valued season."""
    if not _player_exists(conn, player_id):
        raise HTTPException(404, "player not found")
    season_id = _next_season_id(conn, season_id)
    if season_id is None:
        return None
    row = conn.execute(
        f"""
        SELECT {NEXT_COLS}, n.season_id, n.deserved_by_term, n.deserved_years, n.comparables,
               n.n_comparables, n.extension, n.goalie_basis,
               coalesce(n.deserved_star, 0) AS deserved_star,
               coalesce(n.likely_by_term, '[]') AS likely_by_term
          FROM model.next_contract n
          JOIN core.player p USING (player_id)
          JOIN contracts.contract c USING (contract_id)
         WHERE n.player_id = %s AND n.season_id = %s
        """,
        (player_id, season_id),
    ).fetchone()
    if row is None:
        return None
    passed = row["position_group"] in _likely_shown(conn, season_id)
    out = _likely(row, passed or experimental)
    if row["likely_aav"] is None:
        out["likely_status"] = "none"
    else:
        out["likely_status"] = "public" if passed else "experimental"
    if not (passed or experimental):
        out["comparables"] = []
        out["likely_by_term"] = []
    out["rfa_discount"] = out["gap"] if row["fa_status"] == "RFA" else None
    return out


# The newest forecast saved before the day each player signed. A deal already known when the
# forecast was made is no forecast; candidate runs (`value --with`) were never on the site.
PUBLISHED_SQL = f"""
    SELECT {PLAYER_SUMMARY_COLS}, c.contract_id, f.run_at::date AS forecast_on,
           c.signing_date AS signed, c.length_years AS term, c.cap_hit, f.likely_aav, f.likely_term,
           coalesce(t.paid, c.cap_hit) AS paid, f.reported
      FROM contracts.contract c
      JOIN core.player p USING (player_id)
      JOIN LATERAL (
            SELECT r.run_at, n.likely_aav, n.likely_term,
                   n.likely_reported IS NOT NULL AS reported
              FROM model.forecast_next_contract n
              JOIN model.forecast_run r USING (run_id)
             WHERE n.player_id = c.player_id
               AND n.contract_id <> c.contract_id
               AND r.run_at::date < c.signing_date
               AND c.start_season > r.season_id
               AND coalesce(r.params -> 'logics', '[]') = '[]'
               AND NOT n.extended AND n.likely_aav IS NOT NULL
               AND (r.likely_shown IS NULL OR n.position_group = ANY(r.likely_shown))
             ORDER BY r.run_at DESC LIMIT 1) f ON true
      -- The test knows the bonuses that count as pay; one row at most, the newest season's.
      LEFT JOIN model.deal_test t
        ON t.contract_id = c.contract_id AND t.season_id = %s
     WHERE c.status <> 'voided' AND c.signing_status IN ('RFA', 'UFA')
     ORDER BY c.signing_date DESC, c.contract_id
"""


@router.get("/accuracy", response_model=schemas.Accuracy | None, tags=["model"])
def accuracy(conn: Conn):
    """How close the model has been: signed deals predicted from earlier ones, past ranges
    against what happened, and forecasts shown before a player signed (Ville, 2026-12-25)."""
    season_id = _next_season_id(conn, None)
    test = _next_test(conn, season_id) if season_id else None
    if test is None:
        return None
    deals = conn.execute(
        f"""
        SELECT {PLAYER_SUMMARY_COLS}, t.*, c.cap_hit
          FROM model.deal_test t
          JOIN core.player p USING (player_id)
          JOIN contracts.contract c USING (contract_id)
         WHERE t.season_id = %s ORDER BY t.signed, t.contract_id
        """,
        (season_id,),
    ).fetchall()
    ranges = conn.execute(
        """SELECT * FROM model.range_test WHERE season_id = %s
            ORDER BY player_type DESC, tested_season""",
        (season_id,),
    ).fetchall()
    goalies = conn.execute(
        """SELECT t.n_deals, t.mae_guess, t.mae_status, s.salary_cap_upper AS cap
             FROM model.next_contract_goalie_test t
             JOIN core.season s USING (season_id)
            WHERE t.season_id = %s AND t.passed AND s.salary_cap_upper IS NOT NULL""",
        (season_id,),
    ).fetchone()
    since = conn.execute("SELECT min(run_at)::date AS d FROM model.forecast_run").fetchone()["d"]
    return {
        "season_id": season_id,
        "built_at": test["built_at"],
        "in_use": test["passed"] and bool((test["walk_forward"] or {}).get("passed")),
        "deals": deals,
        "ranges": ranges,
        "goalies": goalies,
        "published_since": since,
        "published": conn.execute(PUBLISHED_SQL, (season_id,)).fetchall(),
    }


MOVE_VALUES_SQL = """
    SELECT f.run_id, f.contract_id, f.value, f.gar, f.seasons,
           coalesce(upper(c.years) - r.season_id / 10000, 1) AS seasons_left,
           CASE WHEN p.position IN ('D', 'G') THEN p.position ELSE 'F' END AS position_group
      FROM model.forecast_value f
      JOIN model.forecast_run r USING (run_id)
      JOIN core.player p USING (player_id)
      LEFT JOIN contracts.contract c ON c.contract_id = f.contract_id
     WHERE f.run_id = ANY(%s) AND f.view = 'contract'
"""

MOVER_SQL = f"""
    SELECT v.contract_id, {PLAYER_SUMMARY_COLS}, v.cap_hit, v.value, v.surplus, v.category
      FROM model.forecast_value v
      JOIN contracts.contract c ON c.contract_id = v.contract_id AND c.status = 'active'
      JOIN core.player p ON p.player_id = v.player_id
     WHERE v.run_id = %(last)s AND v.view = 'contract' AND v.contract_id = ANY(%(ids)s)
       AND (%(position)s::text IS NULL
            OR CASE WHEN p.position IN ('D', 'G') THEN p.position ELSE 'F' END = %(position)s)
"""

# The projection's parts, change in goals over the counted steps. `role` is what a defenceman's
# minutes moved: the part of his value that GAR does not explain. At the minimum or maximum pay
# the split is not known.
MOVE_PARTS_SQL = """
    WITH step AS (
        SELECT * FROM unnest(%(a)s::bigint[], %(b)s::bigint[]) AS s (a, b)
    ), pair AS (
        SELECT a.contract_id, a.components AS was, b.components AS now,
               CASE WHEN p.position = 'D' AND (r.market -> 'D' ->> 'price_pct')::numeric > 0
                     AND least(a.value, b.value) > 1000000
                     AND greatest(a.value, b.value) < 0.2 * r.cap
                    THEN (b.value - a.value) / ((r.market -> 'D' ->> 'price_pct')::numeric * r.cap)
                         - (b.gar - a.gar)
                         -- what a drift in the price of a goal did is not his minutes
                         - b.gar * (1 - (q.market -> 'D' ->> 'price_pct')::numeric
                                        / (r.market -> 'D' ->> 'price_pct')::numeric)
                         -- nor what a drift in the price of an hour did
                         - greatest(0, (b.value - %(minimum)s)
                                       / ((r.market -> 'D' ->> 'price_pct')::numeric * r.cap)
                                       - b.gar)
                           * coalesce(1 - (q.market -> 'D' ->> 'ev_pct')::numeric
                                          / nullif((r.market -> 'D' ->> 'ev_pct')::numeric, 0), 0)
                    END AS role
          FROM step
          JOIN model.forecast_run q ON q.run_id = step.a
          JOIN model.forecast_run r ON r.run_id = step.b
          JOIN model.forecast_value a ON a.run_id = step.a AND a.view = 'projection'
          JOIN model.forecast_value b ON b.run_id = step.b AND b.view = 'projection'
                                     AND b.contract_id = a.contract_id
          JOIN core.player p ON p.player_id = b.player_id
         WHERE a.contract_id = ANY(%(ids)s)
    )
    SELECT contract_id, key, sum(goals)::float AS goals
      FROM (SELECT contract_id, k.key,
                   k.value::numeric - coalesce((was ->> k.key)::numeric, 0) AS goals
              FROM pair, jsonb_each_text(now) k
            UNION ALL
            SELECT contract_id, 'role', role FROM pair WHERE role IS NOT NULL) parts
     GROUP BY contract_id, key
"""

# His games on the days counted, for whichever team, and his present team's.
MOVE_GAMES_SQL = """
    WITH game AS (
        SELECT DISTINCT g.game_id, g.home_team, g.away_team
          FROM unnest(%(from)s::date[], %(to)s::date[]) AS d (first, stop)
          JOIN core.game g ON g.game_date >= d.first AND g.game_date < d.stop
         WHERE g.season_id = %(season_id)s AND g.game_type = 2
           AND g.game_state IN ('FINAL', 'OFF')
           AND EXISTS (SELECT FROM core.game_player x WHERE x.game_id = g.game_id)
    )
    SELECT p.player_id,
           (SELECT count(*) FROM game
             WHERE p.current_team_abbrev IN (home_team, away_team))::int AS team_games,
           count(gp.game_id)::int AS games, avg(gp.toi_sec)::float AS toi_per_game_sec
      FROM core.player p
      LEFT JOIN (core.game_player gp JOIN game USING (game_id))
        ON gp.player_id = p.player_id AND gp.toi_sec > 0
     WHERE p.player_id = ANY(%(players)s)
     GROUP BY p.player_id
"""


@router.get("/movers", response_model=schemas.Movers, tags=["model"])
def week_movers(
    conn: Conn,
    position: str | None = Query(None, pattern="^(F|D|G)$"),
    limit: int = Query(10, ge=1, le=50),
):
    """Whose whole-contract value rose or fell most in the last seven days of model runs, and
    why. Runs are compared only when the same model made both, so a change to the model never
    shows as a player's rise or fall (Ville, 2026-12-25)."""
    season_id = _model_season(conn)
    runs = conn.execute(
        """SELECT run_id, season_id, run_at, params, cap, market FROM model.forecast_run
            WHERE season_id = %(s)s AND params ? 'model_version'
              AND coalesce(params -> 'logics', '[]') = '[]'
              AND run_at >= (SELECT max(run_at) FROM model.forecast_run WHERE season_id = %(s)s)
                            - interval '8 days'
            ORDER BY run_at, run_id""",
        {"s": season_id},
    ).fetchall()
    steps, left_out = movers.week_steps(runs)
    values: dict[int, dict[int, dict]] = {}
    for r in conn.execute(
        MOVE_VALUES_SQL, (list({r["run_id"] for step in steps for r in step}),)
    ).fetchall():
        values.setdefault(r["run_id"], {})[r["contract_id"]] = r
    n = len(steps)
    steps, changes = movers.add_up(steps, values)
    out = {"season_id": season_id, "left_out": left_out + n - len(steps)}
    if not steps:
        return out
    days = [(movers.game_days(a["run_at"]), movers.game_days(b["run_at"])) for a, b in steps]
    ids = {"a": [a["run_id"] for a, _ in steps], "b": [b["run_id"] for _, b in steps]}
    moved = [cid for cid, change in changes.items() if abs(change) >= movers.MIN_CHANGE]
    rows = conn.execute(
        MOVER_SQL, {"last": runs[-1]["run_id"], "ids": moved, "position": position}
    ).fetchall()
    for r in rows:
        r["change"] = round(changes[r["contract_id"]])
    rows.sort(key=lambda r: (-r["change"], r["contract_id"]))
    risers = [r for r in rows if r["change"] > 0][:limit]
    fallers = [r for r in reversed(rows) if r["change"] < 0][:limit]
    shown = risers + fallers
    parts: dict[int, dict[str, float]] = {}
    for r in conn.execute(
        MOVE_PARTS_SQL,
        ids | {"ids": [r["contract_id"] for r in shown], "minimum": movers.LEAGUE_MINIMUM},
    ).fetchall():
        parts.setdefault(r["contract_id"], {})[r["key"]] = r["goals"]
    games = {
        r.pop("player_id"): r
        for r in conn.execute(
            MOVE_GAMES_SQL,
            {
                "from": [d for d, _ in days],
                "to": [d for _, d in days],
                "season_id": season_id,
                "players": [r["player_id"] for r in shown],
            },
        ).fetchall()
    }
    for r in shown:
        r["reasons"] = movers.reasons(float(r["change"]), parts.get(r["contract_id"], {}))
        played = games.get(r["player_id"])
        # A team without a game that has a boxscore: nothing is known, not "did not play".
        if played and (played["team_games"] or played["games"]):
            r |= played
    return out | {
        "since": steps[0][0]["run_at"],
        "until": steps[-1][1]["run_at"],
        "nights": sum((stop - first).days for first, stop in days),
        "risers": risers,
        "fallers": fallers,
    }


# Tested deals with a full season behind them. Deals with bonuses are left out: the model's number
# counts a share of them as pay, and the visitor guesses the cap hit.
QUIZ_SQL = f"""
    SELECT t.contract_id, {PLAYER_SUMMARY_COLS}, t.signed, t.term, t.fa_status, c.cap_hit,
           c.start_season, trim(c.signing_team_abbrev) AS signing_team_abbrev,
           t.predicted_known_term AS model_guess, c.created_at, s.salary_cap_upper AS salary_cap
      FROM model.deal_test t
      JOIN contracts.contract c USING (contract_id)
      JOIN core.player p ON p.player_id = t.player_id
      LEFT JOIN core.season s ON s.season_id = c.start_season
     WHERE t.season_id = %s AND c.status <> 'voided' AND t.paid = c.cap_hit AND c.cap_hit >= %s
     ORDER BY t.contract_id
"""

QUIZ_STATS_SQL = """
    SELECT player_id, season_id, sum(games_played)::int AS games_played, sum(goals)::int AS goals,
           sum(assists)::int AS assists, sum(points)::int AS points,
           (sum(games_played * toi_per_game_sec)::float
            / nullif(sum(games_played) FILTER (WHERE toi_per_game_sec IS NOT NULL), 0))
               AS toi_per_game_sec
      FROM core.skater_season_stats
     WHERE league = 'NHL' AND game_type = 2 AND player_id = ANY(%s)
     GROUP BY player_id, season_id
"""


@router.get("/quiz", response_model=schemas.Quiz, tags=["model"])
def contract_quiz(conn: Conn, day: date | None = None):
    """Beat the model: the day's five signed deals to guess, with the model's own guess, made
    from earlier deals only and knowing the length (Ville, 2026-12-26). day: today or earlier."""
    today = max(quiz.today(datetime.now(UTC)), quiz.FIRST_DAY)
    day = day or today
    if not quiz.FIRST_DAY <= day <= today:
        raise HTTPException(404, "no quiz for this day")
    number = (day - quiz.FIRST_DAY).days
    out = {"day": day, "number": number + 1, "first_day": quiz.FIRST_DAY, "today": today}
    season_id = _next_season_id(conn, None)
    if season_id is None:
        return out
    pool = conn.execute(QUIZ_SQL, (season_id, quiz.MIN_CAP_HIT)).fetchall()
    stats = {
        (r["player_id"], r["season_id"]): r
        for r in conn.execute(QUIZ_STATS_SQL, ([d["player_id"] for d in pool],)).fetchall()
    }
    deals = {}
    for d in pool:
        last, before = (stats.get((d["player_id"], s)) for s in quiz.seasons_before(d["signed"]))
        if last and (last["games_played"] or 0) >= quiz.MIN_GAMES:
            deals[d["contract_id"]] = d | {"seasons": [s for s in (last, before) if s]}
    chosen = quiz.pick({c: d["created_at"] for c, d in deals.items()}, number)
    return out | {"deals": [deals[c] for c in chosen]}


# Each player's newest row, his first one, and those where he changed sides of the line.
PAID_OFF_SQL = f"""
    WITH line AS (
        SELECT f.contract_id, f.run_id, f.cap_hit, f.value,
               round(f.value * r.season_progress) AS earned,
               f.value * r.season_progress >= f.cap_hit AS over,
               lag(f.run_id) OVER w AS before,
               lag(f.value * r.season_progress >= f.cap_hit) OVER w AS was_over
          FROM model.forecast_value f
          JOIN model.forecast_run r USING (run_id)
         WHERE f.run_id = ANY(%(runs)s) AND f.view = 'season'
           AND (%(player_id)s::int IS NULL OR f.player_id = %(player_id)s)
        WINDOW w AS (PARTITION BY f.contract_id ORDER BY r.run_at, r.run_id)
    )
    SELECT line.*, {PLAYER_SUMMARY_COLS}
      FROM line
      JOIN contracts.contract c USING (contract_id)
      JOIN core.player p USING (player_id)
     WHERE c.status = 'active' AND c.signing_status <> 'ELC'
       AND (before IS NULL OR over <> was_over OR run_id = %(last)s)
     ORDER BY contract_id, array_position(%(runs)s, run_id)
"""


@router.get("/paid-off", response_model=schemas.PaidOff, tags=["model"])
def paid_off_players(
    conn: Conn,
    player_id: int | None = None,
    top: int | None = Query(None, ge=1, le=20),
):
    """Whose play this season has already been worth his whole season's pay, since when, and
    who is next at this pace (Ville, 2026-12-26). Entry-level deals are left out: their cap
    hit is set by a rule and says nothing about the price of the player.
    top: only the newest dated passes and the next ones, this many each."""
    season_id = _model_season(conn)
    # The model stops writing the season view when the regular season is over: the newest run
    # that has one stays on show through the playoffs and the summer.
    runs = conn.execute(
        """SELECT run_id, season_id, run_at, params, cap, market, season_progress
             FROM model.forecast_run r
            WHERE season_id = %s AND season_progress > 0
              AND coalesce(params -> 'logics', '[]') = '[]'
              AND EXISTS (SELECT FROM model.forecast_value f
                           WHERE f.run_id = r.run_id AND f.view = 'season')
            ORDER BY run_at, run_id""",
        (season_id,),
    ).fetchall()
    if not runs:
        return {"season_id": season_id}
    if player_id is not None:
        return _paid_off(conn, season_id, runs, player_id)
    # Every run of the season is read, and the answer changes only with a new run (or a contract
    # approved since, hence the time limit).
    key = (conn.info.host, conn.info.dbname, runs[-1]["run_id"])
    cached = _paid_off_cache.get("all")
    if cached is None or cached[0] != key or monotonic() - cached[1] > PAID_OFF_CACHE_SEC:
        cached = (key, monotonic(), _paid_off(conn, season_id, runs, None))
        _paid_off_cache["all"] = cached
    out = cached[2]
    if top is None:
        return out
    return out | {"players": paid_off.headliners(out["players"], top)}


PAID_OFF_CACHE_SEC = 600
_paid_off_cache: dict[str, tuple] = {}


def _paid_off(
    conn: psycopg.Connection, season_id: int, runs: list[dict], player_id: int | None
) -> dict:
    last, by_id = runs[-1], {r["run_id"]: r for r in runs}
    games = conn.execute(
        """SELECT 2.0 * count(*) / nullif(count(DISTINCT home_team), 0) AS n,
                  bool_and(game_state IN ('FINAL', 'OFF')) AS over
             FROM core.game WHERE season_id = %s AND game_type = 2""",
        (season_id,),
    ).fetchone()
    stretch = paid_off.stretches(runs)
    rows: dict[int, list[dict]] = {}
    for r in conn.execute(
        PAID_OFF_SQL,
        {"runs": [r["run_id"] for r in runs], "last": last["run_id"], "player_id": player_id},
    ).fetchall():
        rows.setdefault(r["contract_id"], []).append(r)
    players = []
    for turns in rows.values():
        now = turns[-1]
        if now["run_id"] != last["run_id"]:
            continue  # played too little for a value now
        seen = [
            {"run_id": t["run_id"], "before": t["before"], "earned": t["over"]}
            for t in turns
            if t["before"] is None or t["over"] != t["was_over"]
        ]
        paid, paid_on = paid_off.paid_status(seen, now["over"], stretch, by_id)
        to_go = None
        if not paid and games["n"] and not games["over"]:
            to_go = paid_off.games_to_go(
                float(now["cap_hit"]),
                float(now["value"]),
                float(last["season_progress"]),
                float(games["n"]),
            )
        players.append(now | {"paid": paid, "paid_on": paid_on, "games_to_go": to_go})
    players.sort(key=lambda p: (-p["earned"] / p["cap_hit"], p["contract_id"]))
    return {
        "season_id": season_id,
        "season_progress": last["season_progress"],
        "as_of": paid_off.last_game_day(last),
        "tracked_since": paid_off.last_game_day(runs[0]),
        "n_players": len(players),
        "n_paid": sum(p["paid"] for p in players),
        "players": players,
    }


TRADE_BOARD_SQL = f"""
    WITH sk AS (
        SELECT player_id, sum(games_played)::int AS games_played, sum(points)::int AS points
          FROM core.skater_season_stats
         WHERE league = 'NHL' AND game_type = 2 AND season_id = %(season_id)s
           AND player_id = ANY(%(ids)s)
         GROUP BY player_id
    ), gk AS (
        SELECT player_id, sum(games_played)::int AS games_played,
               round(1 - sum(goals_against)::numeric / nullif(sum(shots_against), 0), 3) AS save_pct
          FROM core.goalie_season_stats
         WHERE league = 'NHL' AND game_type = 2 AND season_id = %(season_id)s
           AND player_id = ANY(%(ids)s)
         GROUP BY player_id
    ), con AS (
        SELECT DISTINCT ON (player_id) contract_id, player_id, cap_hit, expiry_status,
               (start_season / 10000 + length_years - 1) * 10000
                 + (start_season / 10000 + length_years) AS end_season
          FROM contracts.contract
         WHERE status = 'active' AND years @> (%(season_id)s / 10000)
           AND player_id = ANY(%(ids)s)
         ORDER BY player_id, cap_hit DESC
    )
    SELECT {PLAYER_SUMMARY_COLS},
           coalesce(gk.games_played, sk.games_played) AS games_played, sk.points, gk.save_pct,
           con.cap_hit, con.end_season, con.expiry_status, ext.extension,
           v.value, v.surplus, v.category
      FROM core.player p
      LEFT JOIN sk USING (player_id)
      LEFT JOIN gk USING (player_id)
      LEFT JOIN con USING (player_id)
      {EXTENSION_JOIN}
      LEFT JOIN model.contract_value v
        ON v.contract_id = con.contract_id AND v.season_id = %(model_season)s
     WHERE p.player_id = ANY(%(ids)s)
"""


# This season and last, for the price estimate: points and minutes over the stints with ice time.
TRADE_FORM_SQL = """
    SELECT player_id, season_id, sum(games_played)::int AS games, sum(points)::int AS points,
           (sum(games_played * toi_per_game_sec) / sum(games_played) / 60.0)::float AS minutes
      FROM core.skater_season_stats
     WHERE league = 'NHL' AND game_type = 2 AND season_id = ANY(%(seasons)s)
       AND player_id = ANY(%(ids)s) AND toi_per_game_sec IS NOT NULL AND games_played > 0
     GROUP BY player_id, season_id
"""

# The same for goalies: games and save percentage less the league's that season.
TRADE_GOALIE_FORM_SQL = """
    WITH gs AS (
        SELECT player_id, season_id, sum(games_played)::int AS games,
               sum(shots_against) AS shots, sum(goals_against) AS goals
          FROM core.goalie_season_stats
         WHERE league = 'NHL' AND game_type = 2 AND season_id = ANY(%(seasons)s)
           AND games_played > 0 AND shots_against > 0
           AND goals_against IS NOT NULL
         GROUP BY player_id, season_id
    ), lg AS (
        SELECT season_id, sum(goals)::float / sum(shots) AS rate FROM gs GROUP BY season_id
    )
    SELECT player_id, season_id, games, lg.rate - goals::float / shots AS above
      FROM gs JOIN lg USING (season_id)
"""

# The share of this season played so far, 0 before its first standings.
SEASON_SHARE_SQL = """
    SELECT least(coalesce(avg(games_played) / 82.0, 0), 1)::float AS share
      FROM core.team_standing
     WHERE season_id = %(season_id)s
       AND snapshot_date = (SELECT max(snapshot_date) FROM core.team_standing
                             WHERE season_id = %(season_id)s)
"""

# How strong each team is at each position: this season's GAR of its best centres (3), wingers
# (4) and defencemen (4), and the value of its best goalie. Rank 1 is the strongest.
TEAM_STRENGTH_SQL = """
    WITH pl AS (
        SELECT trim(p.current_team_abbrev) AS team,
               CASE WHEN p.position IN ('L', 'R') THEN 'W' ELSE p.position END AS pos, g.gar AS x
          FROM core.player p
          JOIN model.skater_gar g ON g.player_id = p.player_id AND g.season_id = %(season_id)s
         WHERE p.current_team_abbrev IS NOT NULL AND p.position <> 'G'
        UNION ALL
        SELECT trim(p.current_team_abbrev), 'G', v.value
          FROM model.contract_value v
          JOIN contracts.contract c USING (contract_id)
          JOIN core.player p ON p.player_id = v.player_id
         WHERE v.season_id = %(model_season)s AND c.status = 'active' AND p.position = 'G'
           AND p.current_team_abbrev IS NOT NULL
    ), top AS (
        SELECT *, row_number() OVER (PARTITION BY team, pos ORDER BY x DESC) AS n FROM pl
    )
    SELECT team, pos, rank() OVER (PARTITION BY pos ORDER BY sum(x) DESC)::int AS rank
      FROM top
     WHERE n <= CASE pos WHEN 'C' THEN 3 WHEN 'G' THEN 1 ELSE 4 END
     GROUP BY team, pos
"""

# A roster player without a contract on file is assumed to cost this much, as on the team page
# (EST_CAP_HIT in the frontend's capOutlook.ts).
NO_CONTRACT_CAP_HIT = 900_000
TEAM_SPACE_SQL = """
    WITH hits AS (
        SELECT trim(p.current_team_abbrev) AS team, c.player_id, c.cap_hit
          FROM contracts.contract c
          JOIN core.player p USING (player_id)
         WHERE c.status = 'active' AND c.years @> (%(season_id)s / 10000)
           AND p.current_team_abbrev IS NOT NULL
    ), roster AS (
        SELECT trim(team_abbrev) AS team, player_id, last_seen_at,
               max(last_seen_at) OVER (PARTITION BY team_abbrev) AS latest
          FROM core.roster_entry
         WHERE season_id = %(season_id)s
    ), costs AS (
        SELECT team, cap_hit FROM hits
        UNION ALL
        SELECT team, %(assumed)s::numeric FROM roster r
         WHERE last_seen_at >= latest - interval '1 day'
           AND NOT EXISTS (SELECT 1 FROM hits h WHERE h.player_id = r.player_id)
    )
    SELECT team,
           (SELECT salary_cap_upper FROM core.season WHERE season_id = %(season_id)s)
             - sum(cap_hit) AS space
      FROM costs
     GROUP BY team
"""


def _trade_form(conn: psycopg.Connection, seasons: list[int], ids: list[int]) -> dict:
    """(player, season) -> (games, points, minutes per game)."""
    return {
        (r["player_id"], r["season_id"]): (r["games"], r["points"], r["minutes"])
        for r in conn.execute(TRADE_FORM_SQL, {"seasons": seasons, "ids": ids}).fetchall()
    }


def _goalie_form(conn: psycopg.Connection, seasons: list[int]) -> dict:
    """(goalie, season) -> (games, save percentage less the league's)."""
    return {
        (r["player_id"], r["season_id"]): (r["games"], r["above"])
        for r in conn.execute(TRADE_GOALIE_FORM_SQL, {"seasons": seasons}).fetchall()
    }


def _team_space(conn: psycopg.Connection, season_id: int) -> dict[str, Decimal | None]:
    params = {"season_id": season_id, "assumed": NO_CONTRACT_CAP_HIT}
    return {r["team"]: r["space"] for r in conn.execute(TEAM_SPACE_SQL, params).fetchall()}


def _position_group(position: str | None) -> str | None:
    return "W" if position in ("L", "R") else position


@router.get("/trade-board", response_model=schemas.TradeBoard, tags=["trades"])
def trade_board_list(conn: Conn):
    """Players the press expects may move before the deadline, most likely first. The reports
    are rumours (nhl_api/trade_board.json); contracts, value and standings are our own data, and
    the price and the fitting teams are our own estimates (nhl_api/trade_price.py)."""
    board = trade_board.load_board()
    season_id = _current_season(conn)
    model_season = _model_season(conn, required=False)
    ids = [e["player_id"] for e in board["players"]]
    rows = {
        r["player_id"]: r
        for r in conn.execute(
            TRADE_BOARD_SQL,
            {
                "season_id": season_id,
                "model_season": model_season,
                "ids": ids,
            },
        ).fetchall()
    }
    last_season = _season_after(season_id, -1)
    form = _trade_form(conn, [season_id, last_season], ids)
    ranks: dict[str, dict[str, int]] = {}
    for r in conn.execute(
        TEAM_STRENGTH_SQL, {"season_id": season_id, "model_season": model_season}
    ).fetchall():
        ranks.setdefault(r["pos"], {})[r["team"]] = r["rank"]
    spaces = _team_space(conn, season_id)
    playoff = trade_board.playoff_share(standings(conn))
    players, settled = [], []
    for entry in board["players"]:
        row = rows.get(entry["player_id"])
        if row is None:  # not in our database
            continue
        out = {**row, **{k: v for k, v in entry.items() if k != "name"}}
        now = row["current_team_abbrev"]
        expiring = row["end_season"] == season_id
        if now and now != entry["team"]:
            settled.append(out | {"outcome": "traded"})
        elif expiring and row["extension"]:
            settled.append(out | {"outcome": "extended"})
        else:
            pending_ufa = expiring and row["expiry_status"] == "UFA"
            share = playoff.get(entry["team"], 0.5)
            p = trade_board.likelihood(entry["stance"], pending_ufa, share)
            pid = entry["player_id"]
            pace = trade_price.blend(form.get((pid, season_id)), form.get((pid, last_season)))
            defence = row["position"] == "D"
            players.append(
                out
                | {
                    "pending_ufa": pending_ufa,
                    "playoff_share": round(share, 2),
                    "likelihood": trade_board.rounded_pct(p),
                    "price": trade_price.price(
                        *pace,
                        defence,
                        pending_ufa,
                        row["surplus"],
                        f"{row['first_name']} {row['last_name']}",
                    )
                    if pace and row["position"] != "G" and row["end_season"]
                    else None,
                    "fits": trade_price.fits(
                        entry["team"],
                        row["cap_hit"],
                        pending_ufa,
                        playoff,
                        spaces,
                        ranks.get(_position_group(row["position"]), {}),
                        entry["linked"],
                    ),
                    "_p": p,
                }
            )
    players.sort(key=lambda r: (-r["_p"], -(r["value"] or 0), r["last_name"]))
    return {
        "season_id": season_id,
        "deadline": board["deadline"],
        "updated": board["updated"],
        "players": players,
        "settled": settled,
    }


TRADE_ASSETS_SQL = f"""
    SELECT {PLAYER_SUMMARY_COLS}, con.cap_hit, con.end_season, con.has_nmc,
           coalesce(con.end_season = %(season_id)s AND con.expiry_status = 'UFA'
                      AND ext.extension IS NULL, false)
             AS pending_ufa,
           ext.extension IS NOT NULL AS extended, v.value, v.surplus
      FROM core.player p
      LEFT JOIN LATERAL (
        SELECT contract_id, cap_hit, expiry_status, has_nmc,
               (start_season / 10000 + length_years - 1) * 10000
                 + (start_season / 10000 + length_years) AS end_season
          FROM contracts.contract c
         WHERE c.player_id = p.player_id AND status = 'active'
           AND years @> (%(season_id)s / 10000)
         ORDER BY cap_hit DESC LIMIT 1
      ) con ON true
      {EXTENSION_JOIN}
      LEFT JOIN model.contract_value v
        ON v.contract_id = con.contract_id AND v.season_id = %(model_season)s
     WHERE p.current_team_abbrev IS NOT NULL
       AND (con.contract_id IS NOT NULL OR EXISTS (
             SELECT 1 FROM core.roster_entry r
              WHERE r.player_id = p.player_id AND r.season_id = %(season_id)s
                AND r.team_abbrev = p.current_team_abbrev
                AND r.last_seen_at >= (SELECT max(l.last_seen_at) - interval '1 day'
                                         FROM core.roster_entry l
                                        WHERE l.team_abbrev = r.team_abbrev
                                          AND l.season_id = r.season_id)))
     ORDER BY con.cap_hit DESC NULLS LAST, p.last_name, p.first_name
"""


@router.get("/trade-assets", response_model=schemas.TradeAssets, tags=["trades"])
def trade_assets(conn: Conn):
    """For the trade simulator: every team's cap room, its players with their estimated trade
    value, and what picks and prospects count for on the same scale (nhl_api/trade_price.py)."""
    season_id = _current_season(conn)
    last_season = _season_after(season_id, -1)
    params = {"season_id": season_id, "model_season": _model_season(conn, required=False)}
    rows = conn.execute(TRADE_ASSETS_SQL, params).fetchall()
    form = _trade_form(conn, [season_id, last_season], [r["player_id"] for r in rows])
    goalie_form = _goalie_form(conn, [season_id, last_season])
    share = conn.execute(SEASON_SHARE_SQL, params).fetchone()["share"]

    def market(r: dict) -> float | None:
        now, last = (r["player_id"], season_id), (r["player_id"], last_season)
        if not r["end_season"]:
            return None
        if r["position"] == "G":
            pace = trade_price.goalie_blend(goalie_form.get(now), goalie_form.get(last), share)
            return round(trade_price.goalie_estimate(*pace), 1) if pace else None
        pace = trade_price.blend(form.get(now), form.get(last))
        if not pace:
            return None
        return round(trade_price.estimate(*pace, r["position"] == "D", r["pending_ufa"]), 1)

    players = [
        r
        | {
            "has_nmc": bool(r["has_nmc"]),
            "market": market(r),
            "dear_contract": trade_price.dear_contract(r["pending_ufa"], r["surplus"]),
        }
        for r in rows
    ]
    return {
        "season_id": season_id,
        "no_contract_cap_hit": NO_CONTRACT_CAP_HIT,
        "picks": trade_price.PICKS,
        "prospects": trade_price.PROSPECTS,
        "scale": trade_price.scale(),
        "teams": [
            {"team_abbrev": t, "space": space}
            for t, space in sorted(_team_space(conn, season_id).items())
        ],
        "players": players,
    }


def _scoped(expr: str, scope: str) -> str:
    """Wrap an aggregate for one scope: "s" = the current season only, "c" = the career."""
    return (
        f"FILTER (WHERE season_id = %(season_id)s AND {expr})"
        if scope == "s"
        else f"FILTER (WHERE {expr})"
    )


# Per-scope totals. Rates use only the stints that report their denominator (TOI, shots), so
# a stint without time on ice does not inflate points per 60 or GAA.
SKATER_AGG = ",\n".join(
    f"sum({col}) {_scoped(cond, sc)} AS {sc}_{name}"
    for sc in ("s", "c")
    for name, col, cond in (
        ("gp", "games_played", "true"),
        ("g", "goals", "true"),
        ("a", "assists", "true"),
        ("p", "points", "true"),
        ("pm", "plus_minus", "true"),
        ("toi", "games_played * toi_per_game_sec", "toi_per_game_sec IS NOT NULL"),
        ("gp_timed", "games_played", "toi_per_game_sec IS NOT NULL"),
        ("p_timed", "points", "toi_per_game_sec IS NOT NULL"),
    )
)
GOALIE_AGG = ",\n".join(
    f"sum({col}) {_scoped(cond, sc)} AS g{sc}_{name}"
    for sc in ("s", "c")
    for name, col, cond in (
        ("gp", "games_played", "true"),
        ("w", "wins", "true"),
        ("so", "shutouts", "true"),
        ("sa", "shots_against", "shots_against IS NOT NULL AND goals_against IS NOT NULL"),
        ("ga_shots", "goals_against", "shots_against IS NOT NULL AND goals_against IS NOT NULL"),
        ("toi", "toi_sec", "toi_sec IS NOT NULL AND goals_against IS NOT NULL"),
        ("ga_timed", "goals_against", "toi_sec IS NOT NULL AND goals_against IS NOT NULL"),
    )
)
CARD_COLS = ", ".join(
    f"{t}.{name.split(' AS ')[1]}"
    for t, agg in (("sk", SKATER_AGG), ("gk", GOALIE_AGG))
    for name in agg.split(",\n")
)
CARD_IDS = "(%(ids)s::int[] IS NULL OR player_id = ANY(%(ids)s))"
CARD_SQL = f"""
    WITH roster AS (
        SELECT DISTINCT ON (player_id) player_id, sweater_number
          FROM core.roster_entry
         WHERE season_id = %(season_id)s AND {CARD_IDS}
         ORDER BY player_id, last_seen_at DESC
    ), sk AS (
        SELECT player_id, {SKATER_AGG}
          FROM core.skater_season_stats
         WHERE league = 'NHL' AND game_type = 2 AND {CARD_IDS}
         GROUP BY player_id
    ), gk AS (
        SELECT player_id, {GOALIE_AGG}
          FROM core.goalie_season_stats
         WHERE league = 'NHL' AND game_type = 2 AND {CARD_IDS}
         GROUP BY player_id
    ), con AS (
        SELECT DISTINCT ON (player_id) contract_id, player_id, cap_hit, signing_status,
               expiry_status,
               (start_season / 10000 + length_years - 1) * 10000
                 + (start_season / 10000 + length_years) AS end_season
          FROM contracts.contract
         WHERE status = 'active' AND years @> (%(season_id)s / 10000) AND {CARD_IDS}
         ORDER BY player_id, cap_hit DESC
    )
    SELECT {PLAYER_SUMMARY_COLS}, r.sweater_number, %(season_id)s AS season_id,
           {CARD_COLS},
           con.cap_hit, con.end_season, con.signing_status, con.expiry_status,
           ext.extension,
           coalesce(vv.value, cv.value) AS value,
           coalesce(vv.surplus, cv.surplus) AS surplus,
           coalesce(vv.category, cv.category) AS category,
           CASE WHEN pi.action_status = 'real' THEN 'action'
                WHEN pi.commons_url IS NOT NULL THEN 'commons' END AS image_kind,
           CASE WHEN pi.action_status = 'real'
                THEN 'https://assets.nhle.com/mugs/actionshots/1296x729/' || p.player_id || '.jpg'
                ELSE pi.commons_url END AS image_url,
           CASE WHEN pi.action_status <> 'real' THEN pi.commons_author END AS image_author,
           CASE WHEN pi.action_status <> 'real' THEN pi.commons_license END AS image_license,
           CASE WHEN pi.action_status <> 'real' THEN pi.commons_page_url END AS image_page_url
      FROM core.player p
      LEFT JOIN core.player_image pi USING (player_id)
      LEFT JOIN roster r USING (player_id)
      LEFT JOIN sk USING (player_id)
      LEFT JOIN gk USING (player_id)
      LEFT JOIN con USING (player_id)
      {EXTENSION_JOIN}
      LEFT JOIN model.contract_value_view vv
        ON vv.contract_id = con.contract_id AND vv.season_id = %(model_season)s
       AND vv.view = 'contract'
      LEFT JOIN model.contract_value cv
        ON cv.contract_id = con.contract_id AND cv.season_id = %(model_season)s
     WHERE p.current_team_abbrev IS NOT NULL AND (%(ids)s::int[] IS NULL OR p.player_id = ANY(%(ids)s))
"""


def _ratio(num, den, scale=1):
    return round(Decimal(num) * scale / den, 3) if num is not None and den else None


def _card(row: dict) -> dict:
    """Shape one CARD_SQL row: skater or goalie totals for the season and the career."""
    goalie = row["position"] == "G"

    def stats(sc: str) -> dict:
        if goalie:
            g = lambda k: row[f"g{sc}_{k}"]  # noqa: E731
            sa, ga = g("sa"), g("ga_shots")
            return {
                "games_played": g("gp"),
                "wins": g("w"),
                "shutouts": g("so"),
                "save_pct": round(1 - Decimal(ga) / sa, 4) if sa else None,
                "goals_against_avg": _ratio(g("ga_timed"), g("toi"), 3600),
            }
        k = lambda name: row[f"{sc}_{name}"]  # noqa: E731
        return {
            "games_played": k("gp"),
            "goals": k("g"),
            "assists": k("a"),
            "points": k("p"),
            "plus_minus": k("pm"),
            "toi_per_game_sec": _ratio(k("toi"), k("gp_timed")),
            "points_per_60": _ratio(k("p_timed"), k("toi"), 3600),
        }

    return {**row, "season": stats("s"), "career": stats("c")}


@router.get("/cards", response_model=list[schemas.PlayerCard], tags=["players"])
def player_cards(
    conn: Conn,
    team: str | None = Query(None, pattern="^[A-Za-z]{3}$"),
    position: str | None = Query(None, pattern="^(F|D|G)$"),
    ids: str | None = Query(None, pattern=r"^\d+(,\d+){0,3}$", description="Up to 4 ids"),
):
    """Player cards for current players: this season's and career regular-season totals,
    the contract in force and its whole-contract valuation. Ordered by points, then name."""
    params: dict = {
        "season_id": _current_season(conn),
        "model_season": _model_season(conn, required=False),
        "ids": [int(i) for i in ids.split(",")] if ids else None,
    }
    sql = CARD_SQL
    if team:
        sql += " AND p.current_team_abbrev = %(team)s"
        params["team"] = team.upper()
    if position == "F":
        sql += " AND p.position IN ('C', 'L', 'R')"
    elif position in ("D", "G"):
        sql += " AND p.position = %(pos)s"
        params["pos"] = position
    sql += (
        " ORDER BY coalesce(sk.s_p, 0) DESC, coalesce(gk.gs_w, 0) DESC, p.last_name, p.first_name"
    )
    return [_card(r) for r in conn.execute(sql, params).fetchall()]


def _share(conn: psycopg.Connection, player_id: int) -> share.Share | None:
    rows = player_cards(conn, team=None, position=None, ids=str(player_id))
    return share.from_card(rows[0]) if rows else None


# HEAD too: some link checkers ask for a picture's headers first.
@router.head("/share/players/{player_id}.png", include_in_schema=False)
@router.get("/share/players/{player_id}.png", response_class=Response, tags=["players"])
def share_picture(conn: Conn, player_id: Annotated[int, Path(ge=1, le=99_999_999)]):
    """The picture shown when a player's page is shared."""
    s = _share(conn, player_id)
    if s is None:
        raise HTTPException(404, "no contract value to show for this player")
    return Response(
        share.picture(s), media_type="image/png", headers={"Cache-Control": "public, max-age=3600"}
    )


@router.get("/share/players/{player_id}/tags", response_class=Response, tags=["players"])
def share_tags(conn: Conn, player_id: Annotated[int, Path(ge=1, le=99_999_999)]):
    """The page tags that go with the picture, for nginx. Empty when there is none: the page
    then keeps the site's own."""
    s = _share(conn, player_id)
    return Response(share.tags(s) if s else "", media_type="text/html")


@router.get("/model", response_model=schemas.ModelInfo, tags=["model"])
def model_info(conn: Conn, season_id: int | None = None):
    """When the valuation was built and on how many contracts."""
    season_id = season_id or _model_season(conn)
    row = conn.execute(
        """
        SELECT f.season_id, f.built_at, f.n_contracts AS n_market_contracts, f.price_pct,
               (SELECT count(*) FROM model.contract_value v WHERE v.season_id = f.season_id)
                 AS n_valued
          FROM model.market_fit f
         WHERE f.season_id = %s
        """,
        (season_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no model run for this season")
    return row


GRADE_CUTS = ((6, "A"), (12, "B"), (20, "C"), (26, "D"))  # ranks out of 32 (Q5)


def grade_for(rank: int, n_teams: int) -> str:
    """A for the top 6 of 32, B 7-12, C 13-20, D 21-26, F the rest; scaled to n_teams."""
    for cut, letter in GRADE_CUTS:
        if rank <= math.ceil(cut * n_teams / 32):
            return letter
    return "F"


@router.get("/teams/grades", response_model=list[schemas.TeamGrade], tags=["model"])
def team_grades(conn: Conn, season_id: int | None = None):
    """Every team's contracts, graded by total surplus against the other teams. Players
    without a contract on file count with the same estimates as in /cap-value, so that a gap in
    the data does not cost a team its grade (Ville 2026-12-25)."""
    season_id = season_id or _model_season(conn)
    rows = conn.execute(
        """
        WITH inforce AS (
            SELECT c.contract_id, c.player_id, trim(p.current_team_abbrev) AS team
              FROM contracts.contract c
              JOIN core.player p USING (player_id)
             WHERE c.status = 'active' AND c.years @> (%(s)s / 10000)
               AND p.current_team_abbrev IS NOT NULL
        ), v AS (
            SELECT i.team, i.player_id, cv.surplus, cv.category,
                   p.first_name || ' ' || p.last_name AS name
              FROM inforce i
              JOIN model.contract_value cv
                ON cv.contract_id = i.contract_id AND cv.season_id = %(s)s
              JOIN core.player p ON p.player_id = i.player_id
        )
        SELECT trim(t.team_abbrev) AS team_abbrev, t.name,
               coalesce(sum(v.surplus), 0) AS total_surplus,
               count(v.surplus) AS n_valued,
               (SELECT count(*) FROM inforce i WHERE i.team = trim(t.team_abbrev)) - count(v.surplus)
                 AS n_unvalued,
               count(*) FILTER (WHERE v.category = 'Bargain') AS bargains,
               count(*) FILTER (WHERE v.category = 'Good value') AS good_value,
               count(*) FILTER (WHERE v.category = 'Fair') AS fair,
               count(*) FILTER (WHERE v.category = 'Overpay') AS overpays,
               count(*) FILTER (WHERE v.category = 'Dead money') AS dead_money,
               (array_agg(v.player_id ORDER BY v.surplus DESC))[1] AS best_player_id,
               (array_agg(v.name ORDER BY v.surplus DESC))[1] AS best_name,
               max(v.surplus) AS best_surplus,
               (array_agg(v.player_id ORDER BY v.surplus ASC))[1] AS worst_player_id,
               (array_agg(v.name ORDER BY v.surplus ASC))[1] AS worst_name,
               min(v.surplus) AS worst_surplus
          FROM core.team t
          LEFT JOIN v ON v.team = trim(t.team_abbrev)
         WHERE t.conference IS NOT NULL
         GROUP BY t.team_abbrev, t.name
        HAVING count(v.surplus) > 0
        """,
        {"s": season_id},
    ).fetchall()
    extra: dict[str, list[Decimal]] = {}
    for p in _cap_value_players(conn, season_id):
        if not p["on_file"]:
            extra.setdefault(p["team_abbrev"], []).append(p["value"] - p["cap_hit"])
    for r in rows:
        estimates = extra.get(r["team_abbrev"], [])
        r["n_estimated"] = len(estimates)
        r["total_surplus"] += sum(estimates, Decimal(0))
    rows.sort(key=lambda r: (-r["total_surplus"], r["team_abbrev"]))
    n = len(rows)
    return [{**r, "rank": i + 1, "grade": grade_for(i + 1, n)} for i, r in enumerate(rows)]


@router.get("/teams/{abbrev}/values", response_model=list[schemas.ContractValueRow], tags=["model"])
def team_values(conn: Conn, abbrev: str, season_id: int | None = None):
    """Valuations of the team's contracts (entry-level deals included), best surplus first."""
    return contract_values(
        conn,
        season_id=season_id,
        order="best",
        position=None,
        team=abbrev,
        category=None,
        signing_status=None,
        include_elc=True,
        limit=500,
        view="projection",
    )


# Everyone who may be in a lineup: the team's players now, and those of the game shown.
LINEUP_PLAYER_SQL = """
    SELECT p.player_id, p.first_name, p.last_name, p.position, p.shoots_catches,
           trim(p.current_team_abbrev) AS current_team_abbrev, p.birth_date, p.headshot_url,
           r.sweater_number, con.cap_hit, v.value, v.category, false AS value_estimated,
           r.on_team,
           nullif(mp.data->>'faceoffsWon', '')::numeric
             + nullif(mp.data->>'faceoffsLost', '')::numeric AS draws,
           mp.games_played AS draw_games, mp.icetime_sec AS season_toi
      FROM core.player p
      LEFT JOIN LATERAL (
          SELECT sweater_number, team_abbrev = %(team)s AS on_team FROM core.roster_entry
           WHERE player_id = p.player_id AND season_id = %(season_id)s
           ORDER BY last_seen_at DESC LIMIT 1) r ON true
      LEFT JOIN LATERAL (
          SELECT contract_id, cap_hit FROM contracts.contract
           WHERE player_id = p.player_id AND status = 'active'
             AND years @> (%(season_id)s / 10000)
           ORDER BY cap_hit DESC LIMIT 1) con ON true
      LEFT JOIN model.contract_value v
        ON v.contract_id = con.contract_id AND v.season_id = %(model_season)s
      LEFT JOIN core.moneypuck_skater_season mp
        ON mp.player_id = p.player_id AND mp.season_id = %(season_id)s
       AND mp.game_type = 2 AND mp.situation = 'all'
     WHERE p.current_team_abbrev = %(team)s OR p.player_id = ANY(%(ids)s)
"""
LINE_HISTORY = 5  # earlier shift charts read when the latest game has none


def _latest_game(conn: psycopg.Connection, team: str) -> dict | None:
    """The team's latest game whose players are loaded."""
    return conn.execute(
        """SELECT g.game_id, g.season_id, g.game_date, trim(g.home_team) AS home_team,
                  trim(g.away_team) AS away_team, g.home_score, g.away_score, g.last_period_type
             FROM core.game g
            WHERE EXISTS (SELECT 1 FROM core.game_player p
                           WHERE p.game_id = g.game_id AND p.team_abbrev = %s)
            ORDER BY g.game_date DESC, g.game_id DESC LIMIT 1""",
        (team,),
    ).fetchone()


def _time_together(conn: psycopg.Connection, team: str, game: dict) -> tuple[dict, str]:
    """Five-on-five time per two teammates, and where it comes from."""
    charts = conn.execute(
        """SELECT f.game_id FROM core.nhl_game_feed f JOIN core.game g ON g.game_id = f.game_id
            WHERE f.status = 'ok' AND f.season_id = %(season)s AND f.game_type IN (2, 3)
              AND %(team)s IN (g.home_team, g.away_team)
              AND (g.game_date, g.game_id) <= (%(day)s, %(id)s)
            ORDER BY g.game_date DESC, g.game_id DESC LIMIT %(n)s""",
        {"season": game["season_id"], "team": team, "day": game["game_date"],
         "id": game["game_id"], "n": LINE_HISTORY},
    ).fetchall()  # fmt: skip
    ids = [c["game_id"] for c in charts]
    source = "earlier_games" if ids else "ice_time"
    if ids and ids[0] == game["game_id"]:
        ids, source = ids[:1], "shifts"
    shifts: dict[int, list] = {i: [] for i in ids}
    for r in conn.execute(
        "SELECT game_id, player_id, team_id, start_sec, end_sec FROM core.nhl_shift"
        " WHERE game_id = ANY(%s)",
        (ids,),
    ):
        shifts[r["game_id"]].append((r["player_id"], r["team_id"], r["start_sec"], r["end_sec"]))
    goalies = {
        r["player_id"]
        for r in conn.execute(
            "SELECT player_id FROM core.game_player WHERE position = 'G'"
            " UNION SELECT player_id FROM core.player WHERE position = 'G'"
        )
    }
    return lineups.recent_time([lineups.shared_time(shifts[i], goalies) for i in ids]), source


def _season_lines(conn: psycopg.Connection, team: str, season_id: int) -> dict[frozenset, dict]:
    """MoneyPuck's 5v5 season totals by the players of the line or pair. Its line id is the
    players' seven-digit ids one after another."""
    rows = conn.execute(
        """SELECT line_id, games_played, icetime_sec, xgoals_pct FROM core.moneypuck_line
            WHERE season_id = %s AND game_type = 2 AND situation = '5on5' AND team = %s""",
        (season_id, team),
    ).fetchall()
    return {
        frozenset(int(r["line_id"][i : i + 7]) for i in range(0, len(r["line_id"]), 7)): r
        for r in rows
        if r["line_id"].isdigit() and len(r["line_id"]) in (14, 21)
    }


def _estimate_values(
    conn: psycopg.Connection,
    people: dict[int, dict],
    season_id: int,
    model_season: int | None,
    floor: Decimal,
) -> None:
    """Fill in a value for skaters whose contract is not on file."""
    ids = [i for i, r in people.items() if r["value"] is None and r["position"] != "G"]
    y = season_id // 10000 - 1
    last = y * 10000 + y + 1
    gar: dict[tuple[int, int], tuple[float, float]] = {
        (r["player_id"], r["season_id"]): (float(r["gar"]), float(r["toi_sec"]))
        for r in conn.execute(
            "SELECT player_id, season_id, gar, toi_sec FROM model.skater_gar"
            " WHERE player_id = ANY(%s) AND season_id = ANY(%s)",
            (ids, [season_id, last]),
        )
    }
    # Usual ice time: this season's, or last season's if he has not played yet.
    toi = {
        r["player_id"]: float(r["toi"])
        for r in conn.execute(
            """SELECT DISTINCT ON (player_id) player_id,
                      sum(toi_per_game_sec * games_played)::float / sum(games_played) AS toi
                 FROM core.skater_season_stats
                WHERE player_id = ANY(%s) AND season_id = ANY(%s) AND league = 'NHL'
                  AND game_type = 2 AND games_played > 0 AND toi_per_game_sec IS NOT NULL
                GROUP BY player_id, season_id ORDER BY player_id, season_id DESC""",
            (ids, [season_id, last]),
        )
    }
    valued: dict[bool, list[tuple[float, float]]] = {True: [], False: []}
    for r in conn.execute(
        """SELECT p.position = 'D' AS defence, v.projected_gar, v.value
             FROM model.contract_value v JOIN core.player p USING (player_id)
            WHERE v.season_id = %s AND p.position <> 'G'""",
        (model_season,),
    ):
        valued[r["defence"]].append((float(r["projected_gar"]), float(r["value"])))
    for i in ids:
        g = lineups.estimated_gar(gar.get((i, season_id)), gar.get((i, last)), toi.get(i, 0.0))
        value = None if g is None else lineups.value_at(g, valued[people[i]["position"] == "D"])
        if value is not None:
            # To the nearest 100 K$: the estimate is not finer than that.
            people[i] |= {"value": max(Decimal(round(value, -5)), floor), "value_estimated": True}


@router.get("/teams/{abbrev}/lineup", response_model=schemas.TeamLineup, tags=["teams"])
def team_lineup(conn: Conn, abbrev: str):
    """Who played in the team's latest game, line by line, and the best lineup by the model's
    value if everyone were healthy."""
    team = abbrev.upper()
    if not conn.execute("SELECT 1 FROM core.team WHERE team_abbrev = %s", (team,)).fetchone():
        raise HTTPException(404, "team not found")
    season_id = _current_season(conn)
    model_season = _model_season(conn, required=False)
    game = _latest_game(conn, team)
    if game and game["season_id"] != season_id:
        game = None  # the season has not started
    dressed = {
        r["player_id"]: r
        for r in conn.execute(
            "SELECT * FROM core.game_player WHERE game_id = %s AND team_abbrev = %s",
            (game["game_id"] if game else None, team),
        )
    }
    people = {
        r["player_id"]: r
        for r in conn.execute(
            LINEUP_PLAYER_SQL,
            {"season_id": season_id, "model_season": model_season, "team": team,
             "ids": list(dressed)},
        )
    }  # fmt: skip
    minimum = conn.execute(
        "SELECT league_min_salary AS m FROM core.season WHERE season_id = %s", (season_id,)
    ).fetchone()
    floor = (minimum and minimum["m"]) or Decimal(0)
    _estimate_values(conn, people, season_id, model_season, floor)
    season_lines = _season_lines(conn, team, season_id)

    def worth(pid: int) -> Decimal:
        value = people[pid]["value"] if pid in people else None
        return value if value is not None else floor

    def person(pid: int, slot: str, toi: int | None = None) -> dict:
        row, box = people.get(pid), dressed.get(pid)
        if row is None:  # dressed, but never on a roster we have read
            first, _, last = box["name"].partition(" ")
            row = dict.fromkeys(schemas.LineupPlayer.model_fields) | {
                "player_id": pid, "first_name": first, "last_name": last or first,
                "position": box["position"], "sweater_number": box["sweater_number"],
                "value_estimated": False, "has_page": False,
            }  # fmt: skip
        return {"has_page": True, **row, "slot": slot, "toi_sec": toi}

    def skater(pid: int, position: str, rank: float) -> lineups.Skater:
        row = people.get(pid) or {}
        draws, games = row.get("draws"), row.get("draw_games")
        return lineups.Skater(
            pid, position, row.get("shoots_catches"),
            float(draws) / games if draws is not None and games else None, rank,
        )  # fmt: skip

    def shape(lines, pairs, goalies: list[int], played: bool) -> dict:
        def unit(seats) -> dict:
            total = season_lines.get(frozenset(pid for _, pid in seats)) or {}
            return {
                "players": [
                    person(pid, slot, dressed[pid]["toi_sec"] if played else None)
                    for slot, pid in seats
                ],
                "games_together": total.get("games_played"),
                "toi_together_sec": total.get("icetime_sec"),
                "xgoals_pct": total.get("xgoals_pct"),
            }

        ids = [pid for seats in (*lines, *pairs) for _, pid in seats]
        return {
            "forwards": [unit(x) for x in lines],
            "defence": [unit(x) for x in pairs],
            "goalies": [
                person(pid, "G", dressed[pid]["toi_sec"] if played else None) for pid in goalies
            ],
            "skater_value": sum((worth(i) for i in ids), Decimal(0)),
            "unvalued": sum(i not in people or people[i]["value"] is None for i in ids),
        }

    latest = None
    if game:
        together, source = _time_together(conn, team, game)
        lines, pairs = lineups.played_lines(
            [
                skater(pid, r["position"], r["toi_sec"])
                for pid, r in dressed.items()
                if r["position"] != "G"
            ],
            together,
        )
        in_net = sorted(
            (r for r in dressed.values() if r["position"] == "G"),
            key=lambda r: (not r["starter"], -r["toi_sec"]),
        )
        latest = shape(lines, pairs, [r["player_id"] for r in in_net], True)
        latest |= {"game": game, "lines_from": source}

    # Players without a value come after everyone else, by ice time this season: they fill the
    # places a team cannot fill with valued players.
    # He must have been on the team's roster this season: the NHL drops long-term injured
    # players from the current one, so being on it today is not asked for.
    pool = [r for r in people.values() if r["current_team_abbrev"] == team and r["on_team"]]

    def rank(r: dict) -> float:
        return float(r["value"]) if r["value"] else float(r["season_toi"] or 0) / 1e6

    best = None
    if any(r["value"] for r in pool):
        lines, pairs = lineups.best_lines(
            [skater(r["player_id"], r["position"], rank(r)) for r in pool if r["position"] != "G"]
        )
        keepers = sorted((r for r in pool if r["position"] == "G"), key=rank, reverse=True)
        if sum(map(len, lines)) == lineups.FORWARDS and sum(map(len, pairs)) == lineups.DEFENCE:
            best = shape(lines, pairs, [r["player_id"] for r in keepers[:2]], False)
    missing, gain = [], None
    if best and latest:
        chosen = [p for u in best["forwards"] + best["defence"] for p in u["players"]]
        chosen += best["goalies"][:1]
        missing = sorted(
            (p for p in chosen if p["player_id"] not in dressed),
            key=lambda p: -worth(p["player_id"]),
        )
        gain = best["skater_value"] - latest["skater_value"]
    return {
        "team_abbrev": team,
        "season_id": season_id,
        "latest": latest,
        "best": best,
        "missing": missing,
        "best_gain": gain,
    }


# Every player who counts for his team: a contract in force, or a place on the current roster
# without one on file (the same players the team page lists).
CAP_VALUE_SQL = """
    WITH latest AS (
        SELECT team_abbrev, max(last_seen_at) - interval '1 day' AS since
          FROM core.roster_entry WHERE season_id = %(season_id)s GROUP BY team_abbrev
    )
    SELECT p.player_id, p.first_name, p.last_name, p.position,
           trim(p.current_team_abbrev) AS team_abbrev,
           CASE p.position WHEN 'D' THEN 'D' WHEN 'G' THEN 'G' ELSE 'F' END AS position_group,
           con.cap_hit, con.signing_status, v.value, (v.value_high - v.value_low) / 2 AS half_range
      FROM core.player p
      JOIN core.team t ON t.team_abbrev = p.current_team_abbrev AND t.conference IS NOT NULL
      LEFT JOIN LATERAL (
          SELECT contract_id, cap_hit, signing_status FROM contracts.contract
           WHERE player_id = p.player_id AND status = 'active'
             AND years @> (%(season_id)s / 10000)
           ORDER BY cap_hit DESC LIMIT 1) con ON true
      LEFT JOIN model.contract_value v
        ON v.contract_id = con.contract_id AND v.season_id = %(season_id)s
     WHERE con.contract_id IS NOT NULL
        OR EXISTS (SELECT 1 FROM core.roster_entry r JOIN latest l USING (team_abbrev)
                    WHERE r.player_id = p.player_id AND r.season_id = %(season_id)s
                      AND r.team_abbrev = p.current_team_abbrev AND r.last_seen_at >= l.since)
     ORDER BY p.player_id
"""
# Half a 90% range for the rough values: 1.5 M$ off on average (lineups.py), 2.06 times that
# if the misses are normally distributed.
ESTIMATE_MARGIN = Decimal(3_100_000)


@router.get("/cap-value", response_model=schemas.CapValue, tags=["model"])
def cap_value(conn: Conn):
    """What every player costs his team and what the model says he is worth this season, for
    comparing how much teams get for their cap."""
    season_id = _model_season(conn)
    return {"season_id": season_id, "players": _cap_value_players(conn, season_id)}


def _cap_value_players(conn: psycopg.Connection, season_id: int) -> list[dict]:
    people = {
        r["player_id"]: r for r in conn.execute(CAP_VALUE_SQL, {"season_id": season_id}).fetchall()
    }
    minimum = conn.execute(
        "SELECT league_min_salary AS m FROM core.season WHERE season_id = %s", (season_id,)
    ).fetchone()
    _estimate_values(conn, people, season_id, season_id, (minimum and minimum["m"]) or Decimal(0))
    players = []
    for r in people.values():
        on_file = r["cap_hit"] is not None
        hit = r["cap_hit"] if on_file else Decimal(NO_CONTRACT_CAP_HIT)
        known = r["value"] is not None
        players.append(
            r
            | {
                "cap_hit": hit,
                "value": r["value"] if known else hit,
                "value_margin": r["half_range"] if r["half_range"] is not None else ESTIMATE_MARGIN,
                "entry_level": r["signing_status"] == "ELC",
                "on_file": on_file,
                "estimated": r["half_range"] is None,
            }
        )
    return players


@router.get("/games", response_model=list[schemas.Game], tags=["games"])
def list_games(
    conn: Conn,
    team: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
):
    return conn.execute(
        """
        SELECT game_id, season_id, game_type, game_date, start_time_utc,
               trim(home_team) AS home_team, trim(away_team) AS away_team,
               home_score, away_score, game_state, last_period_type
          FROM core.game
         WHERE (%(team)s::text IS NULL OR home_team = %(team)s OR away_team = %(team)s)
           AND (%(from)s::date IS NULL OR game_date >= %(from)s)
           AND (%(to)s::date IS NULL OR game_date <= %(to)s)
         ORDER BY game_date, start_time_utc
         LIMIT %(limit)s
        """,
        {"team": team.upper() if team else None, "from": date_from, "to": date_to, "limit": limit},
    ).fetchall()


FORECAST_COLS = """
    g.game_id, g.season_id, g.game_type, g.game_date, g.start_time_utc,
    trim(g.home_team) AS home_team, trim(g.away_team) AS away_team,
    g.home_score, g.away_score, g.game_state, g.last_period_type, f.home_win, f.built_at
"""
FINISHED = "g.game_state IN ('OFF', 'FINAL') AND g.home_score <> g.away_score"


@router.get("/game-forecasts", response_model=schemas.GameForecasts, tags=["games"])
def game_forecasts(conn: Conn, days_back: Annotated[int, Query(ge=0, le=30)] = 3):
    """Coming games and those of the last days, with the home team's chance to win."""
    season_id = _current_season(conn)
    games = conn.execute(
        f"""SELECT {FORECAST_COLS}
              FROM model.game_forecast f JOIN core.game g USING (game_id)
             WHERE g.season_id = %s AND g.game_date >= current_date - %s::int
             ORDER BY g.game_date, g.start_time_utc, g.game_id""",
        (season_id, days_back),
    ).fetchall()
    record = conn.execute(
        f"""SELECT count(*) AS games,
                   count(*) FILTER (WHERE (g.home_score > g.away_score) = (f.home_win >= 0.5))
                     AS favourite_won
              FROM model.game_forecast f JOIN core.game g USING (game_id)
             WHERE g.season_id = %s AND {FINISHED}""",
        (season_id,),
    ).fetchone()
    return {"games": games, "record": record}


@router.get("/game-forecasts/{game_id}", response_model=schemas.GameForecastDetail, tags=["games"])
def game_forecast(conn: Conn, game_id: int):
    row = conn.execute(
        f"""SELECT {FORECAST_COLS}, f.detail
              FROM model.game_forecast f JOIN core.game g USING (game_id)
             WHERE f.game_id = %s""",
        (game_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"no forecast for game {game_id}")
    detail = row.pop("detail")
    sides = [detail["home"], detail["away"]]
    ids = [p["player_id"] for s in sides for p in s["skaters"] + s["goalies"]]
    people = {
        p["player_id"]: p
        for p in conn.execute(
            """SELECT p.player_id, p.first_name, p.last_name, p.position, p.headshot_url,
                      con.cap_hit, v.value
                 FROM core.player p
                 LEFT JOIN LATERAL (
                   SELECT contract_id, cap_hit FROM contracts.contract c
                    WHERE c.player_id = p.player_id AND status = 'active'
                      AND years @> (%(season_id)s / 10000)
                    ORDER BY cap_hit DESC LIMIT 1
                 ) con ON true
                 LEFT JOIN model.contract_value v
                   ON v.contract_id = con.contract_id AND v.season_id = %(model_season)s
                WHERE p.player_id = ANY(%(ids)s)""",
            {
                "season_id": row["season_id"],
                "model_season": _model_season(conn, required=False),
                "ids": ids,
            },
        ).fetchall()
    }
    for s in sides:
        # "position" in the saved row is the group the model counts him in
        s["skaters"] = [
            {**p, "group": p["position"], **people[p["player_id"]]}
            for p in s["skaters"]
            if p["player_id"] in people
        ]
        s["goalies"] = [
            {**p, **people[p["player_id"]]} for p in s["goalies"] if p["player_id"] in people
        ]
    return {**row, **detail}


@router.get("/season-outlook", response_model=schemas.SeasonOutlook, tags=["trades"])
def season_outlook(conn: Conn):
    """Teams, players and the games left, for playing the season on with a trade."""
    row = conn.execute(
        "SELECT season_id, built_at, detail FROM model.season_outlook WHERE season_id = %s",
        (_current_season(conn),),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "no season outlook yet; run nhl-model game-forecast")
    return {**row.pop("detail"), **row}


@router.get("/ingest/runs", response_model=list[schemas.IngestRun], tags=["ops"])
def ingest_runs(conn: Conn, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    return conn.execute(
        """
        SELECT run_id, job, started_at, finished_at, status, stats
          FROM ops.ingest_run ORDER BY run_id DESC LIMIT %s
        """,
        (limit,),
    ).fetchall()


def _current_season(conn: psycopg.Connection) -> int:
    row = conn.execute("SELECT max(season_id) AS s FROM core.roster_entry").fetchone()
    if not row or row["s"] is None:
        raise HTTPException(404, "no roster data yet; run the ingest first")
    return row["s"]


def _model_season(conn: psycopg.Connection, required: bool = True) -> int | None:
    row = conn.execute("SELECT max(season_id) AS s FROM model.contract_value").fetchone()
    if row is None or row["s"] is None:
        if required:
            raise HTTPException(404, "no model run yet; run nhl-model value")
        return None
    return row["s"]


def _player_exists(conn: psycopg.Connection, player_id: int) -> bool:
    return (
        conn.execute("SELECT 1 FROM core.player WHERE player_id = %s", (player_id,)).fetchone()
        is not None
    )
